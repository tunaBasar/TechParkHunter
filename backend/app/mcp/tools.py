"""MCP araçları. YALNIZCA güvenli araçlar vardır (ALLOWED_TOOLS izin listesi).

Bilerek YOK: kuyruk onaylama/gönderme, form doldurma/gönderme, sır okuma/yazma,
sağlayıcı anahtarı ekleme. Uygulamanın geri kalanı app_api köprüsüyle açıktır
(bkz. app/mcp/app_api.py POLICY).
Bu modül `app.platform.secrets`, `app.platform.settings`, kuyruk geçiş/onay
fonksiyonlarını ve gönderici/form kodunu içe aktarmaz (testle doğrulanır).
Araç çıktıları `scrub()` ile sır benzeri alanlardan arındırılır.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from app.api.deps import get_db, get_job_store
from app.mcp import app_api as bridge
from app.mcp import backups, desktop

ALLOWED_TOOLS = frozenset({
    "search_jobs",
    "get_job",
    "evaluate_job",
    "create_application_packet",
    "get_application_packet",
    "get_search_profile",
    "update_search_profile",
    "search_life_document",
    "suggest_life_document_addition",
    "list_approval_queue",
    "add_queue_draft",
    "list_applications",
    "application_stats",
    "search_companies",
    "get_ats",
    "get_cv_inputs",
    "save_packet_text",
    "prepare_apply",
    "list_parks",
    "campaign_candidates",
    "save_campaign_draft",
    "get_cv",
    "upload_cv",
    "list_life_documents",
    "add_life_document",
    "get_applicant_info",
    "update_applicant_info",
    "app_endpoints",
    "app_endpoint_info",
    "app_api",
})

_SECRET_KEY = re.compile(r"(password|passwd|secret|token|api[_-]?key|cookie|credential|authorization)", re.I)
_MAX_TEXT = 20000


def scrub(value: Any) -> Any:
    """Sır benzeri anahtarları (şifre, token, çerez...) yinterlemeli olarak çıkarır."""
    if isinstance(value, dict):
        return {k: scrub(v) for k, v in value.items() if not _SECRET_KEY.search(str(k))}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    return value


def not_ready(what: str) -> dict:
    return {"ok": False, "durum": "hazır_değil", "mesaj": f"{what} henüz hazır değil."}


def _job_view(job, full: bool = False) -> dict:
    d = job.model_dump(mode="json")
    if not full:
        d["description"] = (job.description or "")[:400]
    else:
        d["description"] = (job.description or "")[:_MAX_TEXT]
    ats = job.ats or {}
    base = ats.get("base", {})
    if "matched_labels" not in base:  # eski biçim: ayrıntı "tailored" altında
        base = {**ats.get("tailored", {}), **base}
    packet = ats.get("packet") or {}
    d["ats"] = {"base_score": base.get("score"), "score": job.ats_score,
                "potential_score": (ats.get("potential") or {}).get("score"),
                "addable": (ats.get("potential") or {}).get("addable_labels", []),
                "packet_score": packet.get("score"), "added": packet.get("added_labels", []),
                "signals": base.get("signals", []), "flags": base.get("flags", []),
                "matched": base.get("matched_labels", []),
                "missing": (ats.get("missing") or {}).get("labels",
                                                          base.get("missing_entirely_labels", []))}
    return scrub(d)


def _packet_view(p: dict | None) -> dict:
    if not p:
        return {"ok": True, "paket": None, "mesaj": "Bu ilan için paket yok."}
    d = dict(p)
    path = d.pop("cv_path", None)
    d["cv_hazir"] = bool(path) and d.get("status") in ("ready", "applied", None)
    for k in ("cover_letter",):
        if isinstance(d.get(k), str):
            d[k] = d[k][:_MAX_TEXT]
    return {"ok": True, "paket": scrub(d)}


def read_user_file(file_path: str, max_bytes: int, exts: set[str]) -> tuple[Path, bytes]:
    """Kullanıcının verdiği yerel dosya: tam yol, normal dosya, izinli uzantı, boyut sınırı."""
    raw = (file_path or "").strip().strip('"').strip("'")
    if raw.startswith("file://"):
        from urllib.parse import unquote, urlsplit
        raw = unquote(urlsplit(raw).path)
    if not raw:
        raise ValueError("Dosya yolu boş.")
    p = Path(raw).expanduser()
    if not p.is_absolute():
        raise ValueError("Tam dosya yolu gerekli (ör. ~/Belgeler/cv.pdf).")
    try:
        p = p.resolve(strict=True)
    except (OSError, RuntimeError):
        raise ValueError("Dosya bulunamadı.") from None
    if not p.is_file():
        raise ValueError("Bu yol bir dosya değil.")
    if p.suffix.lower() not in exts:
        raise ValueError("İzinli dosya türleri: " + ", ".join(sorted(exts)) + ".")
    if p.stat().st_size > max_bytes:
        raise ValueError(f"Dosya {max_bytes // (1024 * 1024)} MB'tan büyük olamaz.")
    return p, p.read_bytes()


INSTRUCTIONS = """\
TechPark Hunter: kullanıcının bilgisayarındaki iş başvuru uygulaması. Veriler (ilanlar, ATS puanları,
Hayat Belgesi, paketler, başvuru geçmişi) bu araçlarda; sohbete taşımaya gerek yok, gerektikçe oku.
Kullanıcıyla Türkçe konuş.

Kurulum (kullanıcı isterse ya da eksikse):
- Mevcut CV: get_cv ile bak, upload_cv(dosya yolu) ile yükle. ATS temel puanı bu CV'den hesaplanır.
- Hayat Belgesi: list_life_documents, add_life_document(dosya yolu) (.md, .txt, .pdf).
- Başvuran bilgileri: get_applicant_info, update_applicant_info.
- Dosya yolunu kullanıcı verir; bilmiyorsan sor, tahminle dosya seçme.
- Sağlayıcı anahtarları ve Gmail parolası gibi sırlar yapay zekadan geçmez: kullanıcı uygulamaya kendi girer.

Uygulamadaki diğer her şey (arama planı, arama başlat/durdur, kaynaklar, ayarlar, kampanya taraması,
taslak düzenleme, başvuru durumu, bildirimler...): app_endpoints ile ucu bul, app_endpoint_info ile
gövde biçimini öğren, app_api ile çağır. Örnek: arama planı GET/PUT /api/search-plan, öneri
POST /api/search-plan/suggest, arama başlat POST /api/search/runs, ilerleme GET /api/search/runs/latest.
Hesabı değiştiren çağrıları kullanıcı isteyince yap, önce ne değişeceğini kısaca söyle; silmeden önce sor.

Akış (kullanıcı "bugün ne var", "başvuru hazırla" gibi bir şey derse):
1. İlan bul: search_jobs (varsayılan ATS puanına göre sıralı). Ayrıntı için get_job.
2. ATS puanı: get_ats. base kişinin mevcut CV puanı, potential Hayat Belgesindeki becerilerle
   ulaşılabilecek puan, missing kişide olmayan beceriler.
3. Puanı arttır: get_cv_inputs ile bağlamı al, CV'yi SEN yaz, save_packet_text ile kaydet. Uygulama
   kodla denetler, ATS ile puanlar, PDF üretir. Sonucu tek satırla bildir:
   "ATS 54 -> 71 · eklenen: Docker · eksik: AWS" (ats_before, ats_after, eklenen ve missing).
   dropped boş değilse hangi cümlelerin neden düştüğünü söyle.
4. Başvur: prepare_apply başvuru adresini ve paket indirme adreslerini verir. Formu ve gönderimi
   kullanıcı yapar.
Teknokent e-postası: list_parks, campaign_candidates, sonra her firma için save_campaign_draft.
Taslaklar onay kuyruğuna düşer, kullanıcı uygulamada onaylamadan gitmez.
Humanize: kullanıcı isterse app_endpoints "humanize" uçlarını kullan. Önizleme hiçbir şey yazmaz; önizlemeyi
kullanıcıya eski ve yeni metin olarak göster, kullanıcı kabul ederse accept ucu ({body, original}) ile kaydet,
"geri al" derse revert ucunu çağır. Prompt ve otomatik humanize ayarı humanize/settings ucunda; kullanıcı
istemeden değiştirme. Olgu ekleme.

Kurallar:
- Yalnız Hayat Belgesindeki gerçekleri kullan (search_life_document). Hiçbir şey uydurma. missing
  becerileri CV'ye yazma. Eksik bir bilgi varsa suggest_life_document_addition ile öner.
- Gönderme, form gönderme ve gönderime onay yok. Başvurdum işaretini yalnız kullanıcı başvurduğunu
  söyleyince koy.
- evaluate_job ve create_application_packet uygulamadaki yapay zeka sağlayıcısını kullanır ve kullanıcının
  hesabından harcar. Önce sor; CV yazımı için get_cv_inputs + save_packet_text yolunu tercih et.
- update_search_profile Arama Profilinin tamamını değiştirir: önce get_search_profile, değişikliği
  kullanıcıya göster, onay alınca yaz.
"""


def build_server(**kwargs) -> MCPServer:
    """İzin listesindeki araçlarla MCPServer kurar."""
    mcp = MCPServer("TechPark Hunter", instructions=INSTRUCTIONS, **kwargs)

    @mcp.tool()
    async def search_jobs(query: str = "", decision: Literal["apply", "maybe", "skip", ""] = "",
                          min_score: int | None = None, source: str = "", status: str = "",
                          limit: int = 20, offset: int = 0,
                          sort: Literal["", "fit"] = "") -> dict:
        """İlanları ara/listele (varsayılan ATS puanına göre; sort="fit" yapay zeka uyum puanına
        göre). decision: yapay zeka kararı. ai_eval.breakdown 50'den başlayan artı/eksi kalemler,
        ai_eval.notes puansız notlar."""
        jobs, total = await get_job_store().list(
            status or None, source or None, min_score, query or None, False,
            max(1, min(limit, 50)), max(0, offset), decision=decision or None, sort=sort or None)
        return {"toplam": total, "ilanlar": [_job_view(j) for j in jobs]}

    @mcp.tool()
    async def get_job(job_id: str) -> dict:
        """Tek ilanın ayrıntısı (açıklama, ATS sinyalleri, yapay zeka değerlendirmesi)."""
        job = await get_job_store().get(job_id)
        if not job:
            return {"ok": False, "mesaj": "İlan bulunamadı."}
        return {"ok": True, "ilan": _job_view(job, full=True)}

    @mcp.tool()
    async def evaluate_job(job_id: str) -> dict:
        """İlanın Hayat Belgesine uyum puanını yapay zekayla çıkarır (50 + artı/eksi kalemler; karar
        Arama Profilini de dikkate alır). Sağlayıcı gerekir."""
        from app.ai.evaluate import evaluate_job as run
        from app.ai.providers.base import ProviderError, ProviderNotConfigured

        s = get_job_store()
        job = await s.get(job_id)
        if not job:
            return {"ok": False, "mesaj": "İlan bulunamadı."}
        try:
            return {"ok": True, "degerlendirme": scrub(await run(job, s))}
        except ProviderNotConfigured as exc:
            return {"ok": False, "mesaj": str(exc)}
        except ProviderError as exc:
            return {"ok": False, "mesaj": f"Yapay zeka sağlayıcısı hata verdi: {exc}"}

    @mcp.tool()
    async def create_application_packet(job_id: str) -> dict:
        """İlan için başvuru paketi (CV, cover letter, cevaplar) üretimini arka planda başlatır.
        Hemen {packet_id, status} döner; durum için get_application_packet. Göndermez/başvurmaz."""
        try:
            from app.apply import packets
        except ImportError:
            return not_ready("Başvuru paketi üretimi")
        fn = getattr(packets, "start_packet", None)
        if fn is None:
            return not_ready("Başvuru paketi üretimi")
        if not await get_job_store().get(job_id):
            return {"ok": False, "mesaj": "İlan bulunamadı."}
        try:
            p = await fn(job_id)
        except Exception as exc:  # zaten başvuruldu vb. kullanıcıya düz metin döner
            return {"ok": False, "mesaj": f"Paket başlatılamadı: {str(exc)[:300]}"}
        out = _packet_view(p)
        out.update({"packet_id": p.get("id"), "status": p.get("status"),
                    "mesaj": "Paket hazırlanıyor; birkaç dakika sonra get_application_packet ile bak."
                    if p.get("status") == "generating" else "Paket hazır."})
        return out

    @mcp.tool()
    async def get_application_packet(job_id: str) -> dict:
        """İlanın son başvuru paketini görüntüler (üretmez)."""
        try:
            from app.apply import packets
        except ImportError:
            return not_ready("Başvuru paketi")
        fn = getattr(packets, "get_packet_for_job", None)
        if fn is None:
            return not_ready("Başvuru paketi")
        return _packet_view(fn(job_id))

    @mcp.tool()
    async def get_search_profile() -> dict:
        """Arama Profilini (kalıcı prompt) okur."""
        from app.ai.search_profile import get_profile
        return {"ok": True, **get_profile()}

    @mcp.tool()
    async def update_search_profile(text: str) -> dict:
        """Arama Profilinin tamamını yeni metinle değiştirir; önceki sürüm yedeklenir."""
        from app.ai.search_profile import get_profile, set_profile
        if not text.strip():
            return {"ok": False, "mesaj": "Boş profil kaydedilemez."}
        old = get_profile()["text"]
        try:
            new = set_profile(text)  # geçersizse (uzunluk) yedek oluşmadan hata verir
        except ValueError as exc:
            return {"ok": False, "mesaj": str(exc)}
        backups.backup_profile(old)
        return {"ok": True, "updated_at": new["updated_at"], "onceki_surum_yedeklendi": True}

    @mcp.tool()
    async def search_life_document(query: str, limit: int = 8) -> dict:
        """Hayat Belgesinde arama; ilgili parçaları döner."""
        from app.knowledge.store import search
        hits = search(query, max(1, min(limit, 20)))
        return {"ok": True, "sonuclar": [{"belge": h["filename"], "parca": h["chunk_no"],
                                          "metin": h["text"][:1500]} for h in hits]}

    @mcp.tool()
    async def suggest_life_document_addition(text: str, source_url: str = "", evidence: str = "") -> dict:
        """Hayat Belgesine ekleme ÖNERİSİ bırakır. Doğrudan eklenmez; kullanıcı uygulamada onaylar."""
        from app.knowledge.store import add_suggestion
        text = text.strip()
        if not text or len(text) > 2000:
            return {"ok": False, "mesaj": "Öneri 1-2000 karakter olmalı."}
        s = add_suggestion(source_url.strip() or "Claude (MCP)", text, evidence.strip()[:2000])
        if s is None:
            return {"ok": False, "mesaj": "Bu öneri zaten var."}
        return {"ok": True, "oneri_id": s["id"], "durum": s["status"],
                "mesaj": "Öneri kullanıcının onayına bırakıldı."}

    @mcp.tool()
    async def list_approval_queue(type: Literal["email", "linkedin_invite", "linkedin_message", ""] = "",
                                  limit: int = 50) -> dict:
        """Onay kuyruğundaki bekleyen taslakları okur (onaylamaz)."""
        try:
            from app.outreach import store as oq
        except ImportError:
            return not_ready("Onay kuyruğu")
        items = oq.list_items(type or None, statuses=oq.PENDING)[:max(1, min(limit, 100))]
        keep = ("id", "type", "status", "company", "job_title", "job_id", "contact_name",
                "contact_title", "to_addr", "profile_url", "subject", "body", "warnings", "created_at")
        return {"ok": True, "taslaklar": [scrub({k: i.get(k) for k in keep}) for i in items]}

    @mcp.tool()
    async def add_queue_draft(type: Literal["email", "linkedin_invite", "linkedin_message"],
                              body: str, subject: str = "", to_addr: str = "", profile_url: str = "",
                              company: str = "", job_id: str = "", contact_name: str = "") -> dict:
        """Onay kuyruğuna TASLAK ekler. Gönderilmez; kullanıcı uygulamada inceleyip onaylar."""
        try:
            from app.outreach import store as oq
        except ImportError:
            return not_ready("Onay kuyruğu")
        body = body.strip()
        if not body or len(body) > 8000:
            return {"ok": False, "mesaj": "Metin 1-8000 karakter olmalı."}
        if type == "email" and not (to_addr and "@" in to_addr and subject.strip()):
            return {"ok": False, "mesaj": "Mail taslağı için geçerli alıcı adresi ve konu gerekli."}
        if type != "email" and not profile_url.strip():
            return {"ok": False, "mesaj": "LinkedIn taslağı için profil bağlantısı gerekli."}
        if type == "linkedin_invite" and len(body) > 300:
            return {"ok": False, "mesaj": "Bağlantı isteği notu en fazla 300 karakter olabilir."}
        why = oq.duplicate_exists(type, address=to_addr, profile_url=profile_url,
                                  company_key=company.strip().lower())
        if why:
            return {"ok": False, "mesaj": why}
        warnings = ["Claude (MCP) ile hazırlandı; doğrulayıcıdan geçmedi, göndermeden önce oku."]
        if type == "email":
            from app.email.checks import address_warnings
            warnings += address_warnings(to_addr, company, None)
        item_id = oq.create_item({
            "type": type, "body": body, "subject": subject.strip(), "to_addr": to_addr.strip(),
            "profile_url": profile_url.strip(), "company": company.strip(),
            "company_key": company.strip().lower(), "job_id": job_id.strip(),
            "contact_name": contact_name.strip(), "warnings": warnings})
        if item_id is None:
            return {"ok": False, "mesaj": "Aynı taslak zaten var."}
        return {"ok": True, "id": item_id, "durum": "draft",
                "mesaj": "Taslak onay kuyruğuna eklendi; gönderim yalnızca kullanıcı onayıyla olur."}

    @mcp.tool()
    async def list_applications(query: str = "", status: str = "", limit: int = 50) -> dict:
        """Başvuru geçmişi (içe aktarılanlar dahil)."""
        from app.platform.applications import list_applications as ls
        rows = ls()
        q = query.lower().strip()
        if q:
            rows = [r for r in rows if q in f"{r['company']} {r['position']}".lower()]
        if status:
            rows = [r for r in rows if (r["status"] or "").lower() == status.lower()]
        out = [{k: r[k] for k in ("company", "position", "channel", "location", "applied_at",
                                  "status", "notes")} for r in rows[:max(1, min(limit, 200))]]
        return {"toplam": len(rows), "basvurular": scrub(out)}

    @mcp.tool()
    async def application_stats() -> dict:
        """Başvuru ve ilan istatistikleri."""
        from app.platform.applications import list_applications as ls
        rows = ls()
        by_status: dict[str, int] = {}
        by_channel: dict[str, int] = {}
        for r in rows:
            by_status[r["status"] or "belirsiz"] = by_status.get(r["status"] or "belirsiz", 0) + 1
            by_channel[r["channel"] or "belirsiz"] = by_channel.get(r["channel"] or "belirsiz", 0) + 1
        cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
        s = get_job_store()
        _, jobs_total = await s.list(limit=1)
        _, jobs_apply = await s.list(decision="apply", limit=1)
        return {"basvuru_toplam": len(rows),
                "son_30_gun": sum(1 for r in rows if (r["applied_at"] or "")[:10] >= cutoff),
                "duruma_gore": by_status, "kanala_gore": by_channel,
                "ilan_toplam": jobs_total, "ilan_basvur_karari": jobs_apply}

    @mcp.tool()
    async def search_companies(query: str = "", source: str = "", sector: str = "",
                               limit: int = 20) -> dict:
        """Teknokent şirketlerinde arama."""
        from app.storage.models import CompanyFilter
        rows, total = await get_db().get_companies(CompanyFilter(
            search=query or None, source=source or None, sector=sector or None,
            page=1, per_page=max(1, min(limit, 50))))
        keep = ("id", "name", "source", "sector", "website", "contact_email", "application_status",
                "description")
        out = [{k: (str(r.get(k))[:300] if r.get(k) is not None else None) for k in keep} for r in rows]
        return {"toplam": total, "sirketler": scrub(out)}

    # --- Çekirdek akış: ATS -> CV -> paket -> başvuru (Claude Desktop) ---------------------------

    @mcp.tool()
    async def get_ats(job_id: str) -> dict:
        """İlanın ATS durumu (0 token): base{score,source} temel CV puanı, potential{score,
        addable_labels} Hayat Belgesindeki becerilerle ulaşılabilecek puan, missing kişide olmayan
        beceriler (CV'ye yazılmaz), packet gönderilecek paket CV'sinin puanı."""
        job = await get_job_store().get(job_id)
        if not job:
            return {"ok": False, "mesaj": "İlan bulunamadı."}
        return {"ok": True, "job_id": job.id, "baslik": job.title, "sirket": job.company,
                **desktop.ats_summary(job.ats, job.ats_score)}

    @mcp.tool()
    async def get_cv_inputs(job_id: str) -> dict:
        """Bu ilana CV yazmak için MİNİMUM bağlam: gereksinim satırları, eklenecek beceriler (ilanın
        yazımıyla), Hayat Belgesinden ilgili parçalar, kurallar ve save_packet_text biçimi."""
        from app.jobs.service import job_text

        job = await get_job_store().get(job_id)
        if not job:
            return {"ok": False, "mesaj": "İlan bulunamadı."}
        ats = job.ats or {}
        summ = desktop.ats_summary(ats, job.ats_score)
        addable = desktop.addable_spellings(ats, job_text(job))
        query = " ".join([job.title or "", *summ["matched"], *summ["potential"]["addable_labels"]])
        return {"ok": True, "job_id": job.id, "baslik": job.title, "sirket": job.company,
                "gereksinimler": desktop.requirement_lines(job.description or ""),
                "eklenecek_beceriler": addable, "eslesen": summ["matched"],
                "eksik_yazma": summ["missing"],
                "hayat_belgesi": desktop.life_snippets(query),
                "kurallar": desktop.RULES, "cv_bicimi": desktop.CV_FORMAT,
                "ats": {"base": summ["base"]["score"], "potential": summ["potential"]["score"]}}

    @mcp.tool()
    async def save_packet_text(job_id: str, cv_markdown: str, cover_letter: str = "") -> dict:
        """Claude'un yazdığı CV'yi (cv_bicimi, markdown) ve isteğe bağlı ön yazıyı paket olarak kaydeder.
        Uygulama KODLA denetler (Hayat Belgesi, üslup, yineleme), desteksiz cümleleri düşürür, ATS ile
        puanlar ve PDF üretir. Yapay zeka çağrısı yok. Döner: ats_before, ats_after, dropped, pdf_url."""
        from app.apply import packets
        from app.apply.applicant import full_name, get_applicant
        from app.apply.cvpdf import render_packet_pdf
        from app.apply.generate import _job_context, cv_text, detect_lang, ensure_skills
        from app.jobs.service import ats_score_of, job_text, score_packet_text
        from app.knowledge.store import corpus

        s = get_job_store()
        job = await s.get(job_id)
        if not job:
            return {"ok": False, "mesaj": "İlan bulunamadı."}
        if not cv_markdown.strip() or len(cv_markdown) > _MAX_TEXT or len(cover_letter) > 8000:
            return {"ok": False, "mesaj": "CV 1-20000, ön yazı en çok 8000 karakter olmalı."}
        if packets.already_applied_job(job_id, job):
            return {"ok": False, "mesaj": "Bu ilana zaten başvuruldu."}
        corpus_text = corpus()
        if not corpus_text.strip():
            return {"ok": False, "mesaj": "Hayat Belgesi boş; denetlenecek olgu yok."}
        lang = detect_lang(f"{job.title}\n{job.description}")
        context = _job_context(job)
        cv, dropped = desktop.check_cv(desktop.parse_cv_markdown(cv_markdown), lang=lang,
                                       context=context, corpus_text=corpus_text)
        ctx = packets._ats_ctx()
        ats = packets._fresh_ats(ctx, job)
        addable = list((ats.get("potential") or {}).get("addable") or [])
        addable += [k for k in (ats.get("base") or {}).get("matched") or [] if k not in addable]
        cv["skills"] = ensure_skills(cv["skills"], addable, job_text(job), corpus_text, lang)
        cover = ""
        if cover_letter.strip():
            from app.ai.grounding import finalize_text_code
            res = finalize_text_code(cover_letter, lang, context, corpus_text=corpus_text)
            cover = res["text"]
            dropped += [{"bolum": "on_yazi", "metin": r["text"][:200], "neden": r["reasons"][:3]}
                        for r in res["grounding"]["removed"]]
            dropped += [{"bolum": "on_yazi", "metin": t[:200], "neden": [why]}
                        for why, key in (("üslup", "dropped"), ("yineleme", "duplicates"))
                        for t in res["style"][key]]
        applicant = get_applicant()
        name = (applicant.get("cv_display_name") or "").strip() or full_name(applicant)
        before = desktop.ats_summary(job.ats, job.ats_score)
        packet = None
        if ctx is not None:
            packet = score_packet_text(ctx, job, cv_text(cv, {"name": name}), 0, ats=ats)
            ats = {**ats, "packet": packet}
            await s.update(job.id, {"ats": ats, "ats_score": ats_score_of(ats)})
        warnings = ["Claude (MCP) ile yazıldı; kod denetiminden geçti."]
        if not applicant.get("email") or not name:
            warnings.append("Başvuran bilgileri eksik (ad/e-posta).")
        import uuid as _uuid
        out = packets.packets_dir() / f"mcp-{_uuid.uuid4().hex[:12]}.pdf"
        try:
            info = await render_packet_pdf(cv, applicant, lang, out)
        except Exception as exc:  # noqa: BLE001  PDF yoksa paket yine metinle kaydedilir
            info, out = {"error": str(exc)[:200]}, None
            warnings.append("PDF üretilemedi.")
        if info.get("fits_one_page") is False:
            warnings.append("CV tek sayfaya sığmadı.")
        removed = [{"section": d["bolum"], "text": d["metin"], "reasons": d["neden"]} for d in dropped]
        pid = desktop.insert_ready_packet(job, lang=lang, cv=cv, cover_letter=cover, removed=removed,
                                          cv_path=str(out) if out else "", cv_info=info,
                                          warnings=warnings)
        if getattr(job.status, "value", job.status) in ("new", "shortlisted"):
            await s.update(job.id, {"status": "packet_ready"})
        return {"ok": True, "packet_id": pid,
                "ats_before": before["base"]["score"], "ats_previous": before["score"],
                "ats_after": (packet or {}).get("score"),
                "added": (packet or {}).get("added_labels", []),
                "still_missing": (packet or {}).get("still_missing_labels", []),
                "dropped": dropped[:40], "dropped_count": len(dropped),
                "pdf_url": f"{_base_url()}/api/packets/{pid}/cv.pdf" if out else "",
                "ai_calls": 0, "uyarilar": warnings}

    @mcp.tool()
    async def prepare_apply(job_id: str) -> dict:
        """Başvuruya hazırlık: başvuru adresi, paket indirme adresleri ve adımlar. Başvurmaz; formu
        kullanıcı paketteki bilgilerle doldurur ve gönder düğmesine kendisi basar."""
        from app.apply import packets

        job = await get_job_store().get(job_id)
        if not job:
            return {"ok": False, "mesaj": "İlan bulunamadı."}
        p = packets.get_packet_for_job(job_id)
        ready = bool(p and p.get("status") == "ready")
        hist = packets.company_history(job.company, exclude_ref=packets.job_ref(job_id))
        return {"ok": True, "job_id": job.id, "baslik": job.title, "sirket": job.company,
                "basvuru_adresi": job.apply_url or job.url,
                "zaten_basvuruldu": packets.already_applied_job(job_id, job),
                "ayni_sirkete_onceki": len(hist),
                "paket": None if not p else {
                    "packet_id": p["id"], "status": p.get("status"),
                    "cv_pdf": f"{_base_url()}{p['cv_url']}" if p.get("cv_url") else "",
                    "on_yazi_var": bool(p.get("cover_letter")),
                    "cevap_sayisi": len(p.get("answers") or [])},
                "ats": desktop.ats_summary(job.ats, job.ats_score)["score"],
                "not": desktop.APPLY_NOTE if ready else
                "Önce paket hazırla (save_packet_text ya da create_application_packet). " + desktop.APPLY_NOTE}

    # --- Teknokent kampanyası (yalnız taslak) ---------------------------------------------------

    @mcp.tool()
    async def list_parks() -> dict:
        """Teknokentler: slug, ad, şehir ve kullanıcının firma sayıları."""
        from app.campaign import parks

        counts = {c["slug"]: c for c in parks.park_counts()} if hasattr(parks, "park_counts") else {}
        out = []
        for p in parks.all_parks():
            c = counts.get(p["slug"], {})
            out.append({"slug": p["slug"], "ad": p["name"], "sehir": p.get("city") or "",
                        "firma": c.get("firms", 0), "epostali": c.get("with_email", 0),
                        "yazildi": c.get("emailed", 0)})
        return {"ok": True, "parklar": out}

    @mcp.tool()
    async def campaign_candidates(slugs: list[str], limit: int = 10) -> dict:
        """Seçili teknokentlerde e-posta atılabilecek uygun firmalar (kullanıcının süzgeçleri: şehir,
        sektör, daha önce yazılan, başvurulan, geri dönen elenir). Kısa özet döner."""
        from app.campaign import prepare

        try:
            sel = prepare.select(list(slugs), max(1, min(limit, 50)))
        except Exception as exc:  # bilinmeyen park, başvuran bilgisi eksik
            return {"ok": False, "mesaj": str(exc)[:300]}
        out = [{"company_id": c["id"], "ad": c["name"], "park": p["slug"], "sehir": p.get("city") or "",
                "sektor": (c.get("sector") or "")[:120], "web": c.get("website") or "",
                "faaliyet": (c.get("description") or "")[:300]} for c, p in sel.candidates]
        skipped = {prepare.REASON_LABELS.get(k, k): v for k, v in sel.skipped.items() if v}
        return {"ok": True, "adaylar": scrub(out), "elenen": skipped,
                "not": "Taslak için save_campaign_draft(company_id, subject, body). Gönderim yalnız kullanıcı onayıyla."}

    @mcp.tool()
    async def save_campaign_draft(company_id: str, subject: str, body: str) -> dict:
        """Firma için kampanya e-postası TASLAĞI: kod denetiminden (Hayat Belgesi, üslup, yineleme)
        geçer, imza eklenir, onay kuyruğuna 'draft' (onay bekliyor) düşer. GÖNDERMEZ."""
        from app.ai.signature import sign
        from app.campaign import parks, prepare, template
        from app.config import settings
        from pathlib import Path

        subject, body = subject.strip(), body.strip()
        if not subject or len(subject) > 200 or not body or len(body) > 8000:
            return {"ok": False, "mesaj": "Konu 1-200, metin 1-8000 karakter olmalı."}
        c = next((x for x in parks.user_companies() if str(x["id"]) == str(company_id)), None)
        if c is None:
            return {"ok": False, "mesaj": "Firma bulunamadı."}
        email = (c.get("contact_email") or "").strip().lower()
        if not prepare.EMAIL_OK.match(email):
            return {"ok": False, "mesaj": "Firmanın geçerli e-posta adresi yok."}
        park = parks.get_park(c["source"]) or {"slug": c["source"], "name": c["source"], "city": ""}
        from app.campaign import companies as comp

        uyari = []
        if comp.is_unverified(c):
            uyari.append(comp.UNVERIFIED_WARNING.format(site=c.get("website") or ""))
        if (c.get("email_warning") or "").strip():
            uyari.append("şüpheli adres: " + c["email_warning"])
        try:
            profile = template.load_profile()
        except Exception as exc:  # başvuran bilgisi eksik
            return {"ok": False, "mesaj": str(exc)[:300]}
        context, company = prepare.campaign_context(c, park)
        text, review, dropped = prepare.review_text(body, context, profile.name, company)
        if not text.strip():
            return {"ok": False, "mesaj": "Denetimden sonra metin kalmadı.", "dropped": dropped}
        final = sign(text, name=profile.name, email=getattr(profile, "email", "") or "",
                     phone=getattr(profile, "phone", "") or "", lang="tr")
        cv = Path(settings.CV_PATH).expanduser()
        iid = prepare.create_draft(c, park, subject, final, cv=cv, has_cv=cv.exists(), source="mcp",
                                   review=review, extra_warnings=uyari)
        if iid is None:
            return {"ok": False, "mesaj": "Bu firma için zaten taslak ya da gönderim var."}
        out = {"ok": True, "id": iid, "durum": "draft", "alici": email, "dropped": dropped,
               "mesaj": "Taslak onay kuyruğunda; gönderim yalnız kullanıcı onayıyla."}
        if uyari:
            out["uyari"] = uyari
            out["mesaj"] += (" Dikkat: firmanın sitesi doğrulanmamış ya da adresi şüpheli; kullanıcı siteyi "
                             "Kampanya ekranında onaylamadan bu taslak gönderilmez.")
        return out

    # --- Kurulum: mevcut CV, Hayat Belgesi dosyaları, başvuran bilgileri -------------------------

    @mcp.tool()
    async def get_cv() -> dict:
        """Yüklü mevcut CV: var mı, dosya adı, tarih, tanınan beceriler. ATS temel puanı bu dosyadan
        hesaplanır; CV yoksa temel puan Hayat Belgesi envanterinden gelir."""
        from app.cv import upload as cv_mod
        return {"ok": True, "cv": cv_mod.info()}

    @mcp.tool()
    async def upload_cv(file_path: str) -> dict:
        """Kullanıcının bilgisayarındaki CV PDF'ini mevcut CV olarak yükler (tam yol, ~ olur; en çok
        5 MB, metin seçilebilen PDF). Varsa eskisinin yerine geçer. Ardından tüm ilanlar yapay zekasız
        yeniden puanlanır. Hangi dosya olduğunu kullanıcı söylemediyse sor, tahminle dosya seçme."""
        from app.cv import upload as cv_mod
        try:
            path, data = read_user_file(file_path, cv_mod.MAX_BYTES, {".pdf"})
            cv_mod.validate(data, "application/pdf")
        except ValueError as exc:
            return {"ok": False, "mesaj": str(exc)}
        cv_mod.save(path.name, data)
        rescored = await cv_mod.rescore()
        return {"ok": True, "cv": cv_mod.info(), "yeniden_puanlanan_ilan": rescored}

    @mcp.tool()
    async def list_life_documents() -> dict:
        """Hayat Belgesine yüklenmiş dosyalar (kimlik, ad, tür, boyut, tarih). İçerik için
        search_life_document."""
        from app.knowledge.store import list_documents
        return {"ok": True, "belgeler": list_documents()}

    @mcp.tool()
    async def add_life_document(file_path: str) -> dict:
        """Kullanıcının bilgisayarındaki .md, .txt ya da .pdf dosyasını Hayat Belgesine olduğu gibi
        ekler (tam yol, en çok 5 MB). Yalnız kullanıcının açıkça verdiği dosya; içerik değiştirilmez.
        Sohbette söylenen yeni bilgiler için suggest_life_document_addition kullan."""
        from app.knowledge.store import MAX_BYTES, KnowledgeError, add_document, list_documents
        try:
            path, data = read_user_file(file_path, MAX_BYTES, {".md", ".txt", ".pdf"})
        except ValueError as exc:
            return {"ok": False, "mesaj": str(exc)}
        if any(d["filename"] == path.name and d["size"] == len(data) for d in list_documents()):
            return {"ok": False, "mesaj": "Bu dosya Hayat Belgesinde zaten var."}
        try:
            doc = add_document(path.name, data)
        except KnowledgeError as exc:
            return {"ok": False, "mesaj": str(exc)}
        return {"ok": True, "belge": doc}

    @mcp.tool()
    async def get_applicant_info() -> dict:
        """Başvuran bilgileri (ad, e-posta, telefon, şehir, bağlantılar, okul...). Paket PDF'i ve
        başvuru formları bunları kullanır. alanlar: anahtar ve Türkçe etiket."""
        from app.apply.applicant import get_applicant, schema
        return {"ok": True, "bilgiler": get_applicant(), "alanlar": schema()}

    @mcp.tool()
    async def update_applicant_info(values: dict[str, str]) -> dict:
        """Verilen başvuran bilgisi alanlarını günceller, verilmeyenler aynı kalır; boş dize alanı
        siler. Anahtarlar get_applicant_info'daki alanlar. Şifre ve TC kimlik numarası saklanmaz.
        Kullanıcının verdiği değerleri yaz, tahmin etme."""
        from app.apply.applicant import KEYS, get_applicant, set_applicant
        unknown = sorted(k for k in values if k not in KEYS)
        if unknown:
            return {"ok": False, "mesaj": "Bilinmeyen alan: " + ", ".join(unknown)}
        try:
            set_applicant(values)
        except ValueError as exc:
            return {"ok": False, "mesaj": str(exc)}
        return {"ok": True, "bilgiler": get_applicant()}

    # --- uygulamanın geri kalanı: genel API köprüsü -------------------------------------------

    @mcp.tool()
    async def app_endpoints(search: str = "") -> dict:
        """Uygulamanın tüm API uçları (yöntem, yol, özet). Özel aracı olmayan her iş buradan yapılır:
        arama planı, arama başlatma/durdurma, kaynaklar, ayarlar, yapay zeka yönlendirmesi, kampanya
        taraması, kuyruk taslakları, başvuru durumları, bildirimler, Hayat Belgesi önerileri...
        search: yolda ya da özette geçen kelime (ör. "search", "campaign"). "kapali" alanı olan uçlar
        Claude'a kapalıdır, nedeni yazar."""
        try:
            spec = await bridge.openapi()
        except (RuntimeError, OSError, ValueError) as exc:
            return {"ok": False, "mesaj": f"Uç listesi alınamadı: {exc}"}
        eps = bridge.endpoints(spec, search)
        return {"ok": True, "toplam": len(eps), "uclar": eps}

    @mcp.tool()
    async def app_endpoint_info(method: str, path: str) -> dict:
        """Bir ucun sorgu/yol parametreleri, JSON gövde şeması ve API sözleşmesindeki açıklaması.
        path app_endpoints'teki gibi yazılır ({job_id} dahil). Çağırmadan önce gövde biçimini buradan öğren."""
        try:
            spec = await bridge.openapi()
        except (RuntimeError, OSError, ValueError) as exc:
            return {"ok": False, "mesaj": f"Uç bilgisi alınamadı: {exc}"}
        info = bridge.endpoint_info(spec, method, path)
        if info is None:
            return {"ok": False, "mesaj": "Böyle bir uç yok; app_endpoints ile bak."}
        return {"ok": True, "uc": info}

    @mcp.tool()
    async def app_api(method: str, path: str, body: Any = None,
                      params: dict[str, Any] | None = None) -> dict:
        """Uygulamanın API'sini çağırır; istek kullanıcının bilgisayarında çalışan uygulamaya gider
        (kapalıysa pencere açmadan başlatılır), sonuç uygulamada da görünür. path /api/ ile başlar,
        {..} yerine gerçek değer yazılır; body JSON gövde, params sorgu parametreleri.
        Kullanıcının hesabını değiştiren çağrıları (ayarlar, arama planı, kaynaklar, silme) kullanıcı
        istediğinde yap; silmeden önce sor. Gönderme, gönderime onay, sır ve anahtar yazma, tüm veriyi
        dışa/içe aktarma kapalıdır."""
        return await bridge.call(method, path, body, params)

    return mcp


def _base_url() -> str:
    """Yerel uygulamanın adresi (PDF bağlantıları için). Claude Desktop yapılandırması TPH_APP_URL verir."""
    import os

    from app.config import settings
    return (os.environ.get("TPH_APP_URL") or getattr(settings, "MCP_PUBLIC_URL", "") or "").rstrip("/")
