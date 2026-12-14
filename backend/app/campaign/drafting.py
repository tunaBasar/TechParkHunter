"""Kampanya taslaklarını yapay zekayla yazar ve AYRI, BAĞIMSIZ bir çağrıyla inceletir.

Her firma için:
1. Yazım (`outreach` görevi): firma bilgisi + Başvuran bilgileri + tercihler; yönlendirici Hayat
   Belgesini ve Arama Profilini ekler. Çıktı {subject, body} -> finalize_text (grounding + üslup).
2. İnceleme (`validate` görevi): yazım çağrısının mesajları YOKTUR; yalnız taslak, firma bilgisi ve
   Hayat Belgesi. İşe alan kişinin gözüyle {ok, issues, subject?, body?}. Düzeltme gelirse bir kez
   uygulanır ve yeniden finalize_text'ten geçer.
Aynı anda en çok 2 çağrı. Sınır (429) gelirse yazılanlar kalır, iş `limited` biter.
Testler `run_task`, `finalize` ve `ai_status`'u değiştirir.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from app.ai.providers.base import ProviderError, ProviderLimited, ProviderNotConfigured

log = logging.getLogger(__name__)
CONCURRENCY = 2
LIFE_DOC_MAX = 12000

WRITE_SYSTEM = (
    "Bir teknoparktaki firmaya, açık ya da yakında açılacak bir pozisyon için kısa bir başvuru maili "
    "yazıyorsun. Gönderen kullanıcının kendisi, birinci tekil şahıs. Türkçe, 90-140 kelime, düz ve kişisel. "
    "İlk cümlede kim olduğunu ve hangi rolü istediğini söyle. Firmanın adını doğru yaz; verilen firma "
    "bilgisinde somut bir dayanak varsa onunla kullanıcının Hayat Belgesindeki gerçek bir deneyimi arasında "
    "tek somut bağ kur, dayanak yoksa firma cümlesi yazma. Aynı olguyu iki kez söyleme. Yalnız Hayat Belgesi ve Başvuran bilgilerindeki olguları kullan, "
    "yeni olgu ekleme. Parantez içi açıklama, büyük harfle vurgu, kalıp ve abartılı ifade kullanma. "
    "CV ekliyse ekte olduğunu söyle. Selamlamayla başla. İmza, ad soyad, e-posta, telefon ya da "
    "'bana şuradan ulaşabilirsiniz' satırı YAZMA; imzayı sistem ekler."
)
REVIEW_SYSTEM = (
    "Bir işe alım sorumlusunun gözüyle, sana verilen başvuru mailini bağımsız olarak inceliyorsun. "
    "Maili kimin nasıl yazdığını bilmiyorsun. Kurallar: kişi hakkındaki her iddia verilen HAYAT BELGESİNDE "
    "açıkça geçmeli; firma adı FİRMA bilgisindekiyle aynı olmalı; kalıp ya da yapay zeka kokan ifade, parantez "
    "içi açıklama, büyük harf abartısı olmamalı; aynı olgu iki kez geçmemeli; ilk cümle kim olduğunu ve "
    "hangi rolü istediğini söylemeli; kısa ve kişisel olmalı. İmza ve iletişim satırlarını sistem ekler, "
    "onları inceleme ve düzeltilmiş body'ye yazma. Sorun yoksa ok=true ve issues boş. "
    "Sorun varsa ok=false, issues'a kısa Türkçe maddeler yaz ve düzeltilmiş subject ve body ver; düzeltmede "
    "yeni olgu ekleme, yalnız sorunlu kısmı düzelt."
)
MAIL_SCHEMA = {"type": "object", "required": ["subject", "body"],
               "properties": {"subject": {"type": "string"}, "body": {"type": "string"}}}
REVIEW_SCHEMA = {"type": "object", "required": ["ok", "issues"],
                 "properties": {"ok": {"type": "boolean"}, "issues": {"type": "array", "items": {"type": "string"}},
                                "subject": {"type": "string"}, "body": {"type": "string"}}}


def review_system(lang: str = "tr") -> str:
    """Bağımsız inceleme çağrısının sistem metni: tek yer. Yazım kalitesi ölçütü
    (app/ai/style/fewshot.reviewer_rubric) hazır olduğunda buraya eklenir."""
    try:
        from app.ai.style.fewshot import reviewer_rubric  # writing-quality hattı
    except Exception:  # noqa: BLE001 - henüz yoksa yalnız temel kurallar
        return REVIEW_SYSTEM
    rubric = (reviewer_rubric(lang, "outreach") or "").strip()
    return REVIEW_SYSTEM + ("\n\nÖLÇÜT:\n" + rubric if rubric else "")


# ---- değiştirilebilir dış bağımlılıklar ----

async def run_task(*a, **k):
    from app.ai.router import run_task as rt

    return await rt(*a, **k)


async def finalize(text: str, context: str) -> str:
    from app.ai.grounding import finalize_text

    out = await finalize_text(text, "outreach", "tr", context=context)
    return (out.get("text") or "").strip()


def ai_status() -> dict:
    """{available, reason, label}. Sağlayıcı yoksa ya da sınırdaysa available=False."""
    from app.ai.providers.registry import get_registry

    try:
        reg = get_registry()
        lim = reg.limit_for_task("outreach")
        if lim:
            return {"available": False, "reason": lim.message("yeniden açılır"), "label": ""}
        rec, _ = reg.for_task("outreach")
        return {"available": True, "reason": "", "label": rec.get("label") or "Yapay zeka"}
    except ProviderNotConfigured:
        return {"available": False, "label": "",
                "reason": "Yazım için yapay zeka sağlayıcısı atanmamış (Ben > Sağlayıcılar)."}
    except Exception as exc:  # noqa: BLE001
        return {"available": False, "label": "", "reason": f"Yapay zeka sağlayıcısı okunamadı: {type(exc).__name__}"}


# ---- istemler ----

def company_info(c: dict, park: dict) -> str:
    lines = [f"Firma: {c['name']}", f"Teknopark: {park['name']}"]
    if park.get("city"):
        lines.append(f"Şehir: {park['city']}")
    for k, label in (("sector", "Sektör"), ("description", "Faaliyet alanı"), ("website", "Web sitesi")):
        if c.get(k):
            lines.append(f"{label}: {str(c[k])[:1500]}")
    return "\n".join(lines)


def writer_prompt(c: dict, park: dict, profile) -> str:
    from app.campaign.template import city_line

    me = [f"Ad soyad: {profile.name}"]
    for label, v in (("Hedef rol", profile.role), ("Şu anki şirket", profile.current_company),
                     ("Üniversite", profile.university), ("Bölüm", profile.degree),
                     ("Mezuniyet yılı", profile.graduation_year), ("E-posta", profile.email),
                     ("Telefon", profile.phone), ("GitHub", profile.github), ("Portfolyo", profile.portfolio),
                     ("LinkedIn", profile.linkedin)):
        if v:
            me.append(f"{label}: {v}")
    pref = city_line(profile, park.get("city") or "")
    if pref:
        me.append(f"Çalışma tercihi: {pref}")
    me.append(cv_note(profile.has_cv))
    return f"FİRMA:\n{company_info(c, park)}\n\nBAŞVURAN:\n" + "\n".join(me)


def cv_note(has_cv: bool) -> str:
    return ("EK: CV ekli; ekte olduğunu söyleyebilirsin." if has_cv else
            "EK: CV eklenmeyecek; CV'den ek diye söz etme, 'ekte' deme.")


def review_prompt(c: dict, park: dict, subject: str, body: str, life_doc: str, has_cv: bool = True) -> str:
    return (f"FİRMA:\n{company_info(c, park)}\n\n{cv_note(has_cv)} Mail ekten bunun tersini söylüyorsa sorun say.\n\nHAYAT BELGESİ:\n<<<\n{life_doc or '(boş)'}\n>>>\n\n"
            f"İNCELENECEK MAIL:\nKonu: {subject}\n\n{body}")


def _life_doc() -> str:
    try:
        from app.knowledge.store import full_text

        return full_text(LIFE_DOC_MAX)
    except Exception:
        return ""


def signed(body: str, profile) -> str:
    """Modelin yazdığı imza/iletişim satırlarını atıp Başvuran bilgilerinden tek imza ekler."""
    from app.ai.signature import sign

    return sign(body, name=profile.name, email=getattr(profile, "email", "") or "",
                phone=getattr(profile, "phone", "") or "", lang="tr")


def unsigned(body: str, profile) -> str:
    from app.ai.signature import strip_signature

    return strip_signature(body or "", profile.name)[0]


async def write_one(c: dict, park: dict, profile, life_doc: str, on_phase=lambda p: None) -> tuple[str, str, dict]:
    """(konu, gövde, review). ProviderLimited yukarı çıkar."""
    ctx = company_info(c, park)
    on_phase("write")
    data = await run_task("outreach", WRITE_SYSTEM, writer_prompt(c, park, profile), MAIL_SCHEMA, lang="tr",
                          knowledge_query=ctx)
    data = data if isinstance(data, dict) else {}
    body = await finalize(unsigned(data.get("body", ""), profile), ctx)
    subject = (data.get("subject") or "").strip().splitlines()[0][:120] if data.get("subject") else ""
    subject = subject or (f"{profile.role} başvurusu - {profile.name}" if profile.role else f"İş başvurusu - {profile.name}")
    on_phase("review")
    review = {"ok": True, "issues": [], "revised": False}
    try:
        r = await run_task("validate", review_system("tr"), review_prompt(c, park, subject, body, life_doc, profile.has_cv),
                           REVIEW_SCHEMA, max_tokens=2048)
    except ProviderLimited:
        raise
    except Exception as exc:  # noqa: BLE001 - inceleme yapılamadıysa taslak yine kuyruğa, uyarıyla
        log.warning("Kampanya incelemesi yapılamadı: %s", type(exc).__name__)
        return subject, signed(body, profile), {"ok": False, "issues": ["İnceleme yapılamadı; elle kontrol et."],
                                                "revised": False}
    r = r if isinstance(r, dict) else {}
    review["ok"] = bool(r.get("ok"))
    review["issues"] = [str(x) for x in (r.get("issues") or [])][:10]
    if not review["ok"] and (r.get("body") or "").strip():
        body = await finalize(unsigned(r["body"], profile), ctx)  # bir kez düzelt, yeniden doğrula
        if (r.get("subject") or "").strip():
            subject = r["subject"].strip().splitlines()[0][:120]
        review["revised"] = True
    return subject, signed(body, profile), review


# ---- arka plan işi ----

def start(sel, label: str, first: tuple | None = None) -> dict:
    """Taslak işini başlatır (kullanıcı başına tek). `first`: uçta zaten yazılmış ilk firmanın sonucu."""
    from app.campaign import scan

    uid = scan._uid()
    cur = scan._jobs.get(uid)
    if cur and cur["state"] == "running":
        raise scan.ScanBusy("Başka bir kampanya işi sürüyor; bitmesini bekle ya da durdur.")
    cancel = {"flag": False}
    total = len(sel.candidates)
    job = {**scan.idle_job(), "id": uuid.uuid4().hex[:12], "kind": "draft", "slug": "", "state": "running",
           "phase": "write", "total": total, "done": 0, "detail": f"{label} yazıyor (0/{total})",
           "started_at": scan._now(), "result": {"prepared": 0, "ids": [], "revised": 0, "remaining": total},
           "_cancel": cancel}
    scan._jobs[uid] = job
    job["_task"] = asyncio.create_task(_run(job, sel, label, first, cancel))
    return scan.public(job)


async def _run(job: dict, sel, label: str, first, cancel: dict) -> None:
    from app.campaign import prepare, scan

    life_doc = _life_doc()
    sem = asyncio.Semaphore(CONCURRENCY)
    limited: dict = {}
    total = len(sel.candidates)

    def mark(c, park, subject, body, review):
        iid = prepare.create_draft(c, park, subject, body, cv=sel.cv, has_cv=sel.profile.has_cv,
                                   source="ai", review=review)
        res = job["result"]
        if iid is not None:
            res["prepared"] += 1
            res["ids"].append(iid)
            res["revised"] += bool(review.get("revised"))
        job["done"] += 1
        res["remaining"] = total - job["done"]

    async def one(c, park):
        async with sem:
            if cancel["flag"] or limited:
                return

            def phase(p):
                job["phase"] = p
                job["detail"] = (f"{label} yazıyor" if p == "write" else "İnceleniyor") + f" ({job['done']}/{total})"

            try:
                subject, body, review = await write_one(c, park, sel.profile, life_doc, phase)
            except ProviderLimited as exc:
                limited["reason"] = exc.message("yeniden açılır")
                return
            except Exception as exc:  # noqa: BLE001 - bir firmanın hatası işi durdurmaz
                log.warning("Kampanya taslağı yazılamadı: %s", type(exc).__name__)
                job["done"] += 1
                job["result"]["remaining"] = total - job["done"]
                return
            if not cancel["flag"]:
                mark(c, park, subject, body, review)

    try:
        rest = sel.candidates
        if first is not None:
            (c, park), (subject, body, review) = first
            mark(c, park, subject, body, review)
            rest = sel.candidates[1:]
        await asyncio.gather(*(one(c, p) for c, p in rest))
        r = job["result"]
        if cancel["flag"]:
            job.update(state="cancelled", detail=f"Durduruldu; {r['prepared']} taslak hazır.")
        elif limited:
            job.update(state="limited", error=limited["reason"],
                       detail=f"{r['prepared']} taslak hazır, {r['remaining']} firma kaldı. {limited['reason']}")
            r["reason"] = limited["reason"]
        else:
            job.update(state="done", detail=f"{r['prepared']} taslak hazır, {r['revised']} tanesi incelemede düzeltildi.")
    except asyncio.CancelledError:
        job.update(state="cancelled", detail=f"Durduruldu; {job['result']['prepared']} taslak hazır.")
    except Exception as exc:  # noqa: BLE001
        log.exception("Kampanya taslak işi hata verdi")
        job.update(state="error", error=f"Taslak işi başarısız: {type(exc).__name__}")
    finally:
        job["finished_at"] = scan._now()


async def begin(slugs: list[str], limit: int, use_template: bool) -> dict:
    """POST /api/campaign/prepare gövdesi. Bkz. docs/api_contract.md."""
    from app.campaign import prepare

    sel = prepare.select(slugs, limit)
    if use_template:
        return prepare.prepare_template(sel)
    st = ai_status()
    consent = {"mode": "needs_template_consent", "candidates": len(sel.candidates), "skipped": sel.skipped}
    if not st["available"]:
        return {**consent, "reason": st["reason"], "template": prepare.template_sample(sel)}
    if not sel.candidates:
        return {"mode": "ai", "job_id": None, "candidates": 0, "calls_estimate": 0, "skipped": sel.skipped}
    c, park = sel.candidates[0]
    try:  # ilk çağrı uçta: 429 gelirse hiçbir taslak yazılmadan onay sorulur
        first = await write_one(c, park, sel.profile, _life_doc())
    except ProviderLimited as exc:
        return {**consent, "reason": exc.message("yeniden açılır"), "template": prepare.template_sample(sel)}
    except (ProviderError, ProviderNotConfigured) as exc:
        return {**consent, "reason": f"Yapay zeka çağrısı başarısız: {exc}"[:300],
                "template": prepare.template_sample(sel)}
    job = start(sel, st["label"], ((c, park), first))
    return {"mode": "ai", "job_id": job["id"], "candidates": len(sel.candidates),
            "calls_estimate": 2 * len(sel.candidates), "skipped": sel.skipped}
