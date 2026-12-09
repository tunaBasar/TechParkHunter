"""MCP araçları. YALNIZCA güvenli araçlar vardır (ALLOWED_TOOLS izin listesi).

Bilerek YOK: kuyruk onaylama/gönderme, form doldurma/başvurma, "başvuruldu"
işaretleme, sır okuma/yazma, sağlayıcı anahtarları, ayarlardan limit değiştirme.
Bu modül `app.platform.secrets`, `app.platform.settings`, kuyruk geçiş/onay
fonksiyonlarını ve gönderici/form kodunu içe aktarmaz (testle doğrulanır).
Araç çıktıları `scrub()` ile sır benzeri alanlardan arındırılır.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer

from app.api.deps import get_db, get_job_store
from app.mcp import store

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
    tailored = ats.get("tailored", {})
    d["ats"] = {"base_score": ats.get("base", {}).get("score"), "score": tailored.get("score"),
                "signals": tailored.get("signals", []), "flags": tailored.get("flags", []),
                "matched": tailored.get("matched_labels", []),
                "missing": tailored.get("missing_entirely_labels", [])}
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


def build_server(**kwargs) -> MCPServer:
    """İzin listesindeki araçlarla MCPServer kurar."""
    mcp = MCPServer("TechPark Hunter", instructions=(
        "Kullanıcının iş başvuru asistanı. Gönderme, onaylama, başvurma ve sır erişimi yoktur; "
        "mail/davet taslakları kullanıcının onay kuyruğuna taslak olarak düşer."), **kwargs)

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
        store.backup_profile(old)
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

    return mcp
