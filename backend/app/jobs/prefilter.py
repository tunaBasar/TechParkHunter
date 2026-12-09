"""Yapay zekaya gitmeden önce açık bölge kısıtı olan ilanları eler.

Yalnızca açık işaretler ("US Only", "must reside in ...") dikkate alınır. Kabul edilen
bölgeler kullanıcı ayarından gelir (`prefilter_allowed_regions`); kısıt cümlesinde ya da
konumda kabul edilen bir bölge geçiyorsa ya da emin olunamıyorsa ilan süzülmez.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

DEFAULT_ALLOWED = ["Türkiye", "Worldwide", "Anywhere", "Europe", "EMEA"]
SETTING = "prefilter_allowed_regions"

# Bölge sözlüğü: "X only" kalıbında yalnızca bunlar tanınır (belirsiz sözcükler süzülmez).
_REGIONS = (r"U\.?S\.?A?\.?|United States(?: of America)?|Canada|U\.?K\.?|United Kingdom|EU|"
            r"European Union|North America|Americas|LATAM|Latin America|Australia|New Zealand|"
            r"India|Germany|France|Spain|Brazil|Mexico|Singapore|Japan|APAC|Ireland|Netherlands|"
            r"Poland|Portugal|Argentina|Colombia|Philippines|Nigeria|Kenya|South Africa|Israel")
_ONLY_RX = re.compile(rf"(?<![\w.])((?:{_REGIONS})(?:\s*(?:/|,|&|and|or)\s*(?:{_REGIONS}))*)\s*[-–(]?\s*only\b", re.I)
_RESIDE_RXS = [
    re.compile(r"\bmust\s+(?:currently\s+)?(?:reside|live|be\s+(?:located|based|resident|living))\s+(?:in|within)\s+(?:the\s+)?([^.;\n]{2,80})", re.I),
    re.compile(r"\bonly\s+open\s+to\s+(?:candidates|applicants|people|individuals)?\s*(?:currently\s+)?(?:residing|located|based|living)\s+(?:in|within)\s+(?:the\s+)?([^.;\n]{2,80})", re.I),
    re.compile(r"\bopen\s+only\s+to\s+(?:candidates|applicants|residents)\s*(?:currently\s+)?(?:residing|located|based|living|of)?\s*(?:in|within)?\s*(?:the\s+)?([^.;\n]{2,80})", re.I),
    re.compile(r"\b(?:residents|citizens)\s+of\s+(?:the\s+)?([^.;\n]{2,60}?)\s+only\b", re.I),
]
_ALIASES = {"türkiye": ["turkey", "türkiye", "turkiye"], "worldwide": ["worldwide", "global", "anywhere"],
            "anywhere": ["anywhere", "worldwide", "global"], "europe": ["europe", "european"],
            "emea": ["emea"]}
_LOOKUP_CHARS = 2500  # açıklamanın başı yeterli; sonraki cümleler genelde yasal metindir


def allowed_regions() -> list[str]:
    try:
        from app.platform.settings import get_setting
        v = get_setting(SETTING, None)
    except Exception:  # noqa: BLE001
        v = None
    return [str(x) for x in v] if isinstance(v, list) and v else list(DEFAULT_ALLOWED)


def _mentions_allowed(text: str, allowed: list[str]) -> bool:
    low = text.lower()
    for region in allowed:
        r = region.lower().strip()
        for alias in {r, *_ALIASES.get(r, [])}:
            if alias and re.search(rf"(?<!\w){re.escape(alias)}(?!\w)", low):
                return True
    return False


def check(job, allowed: list[str] | None = None) -> str | None:
    """Süzülmesi gerekiyorsa gerekçe metni, yoksa None."""
    allowed = allowed if allowed is not None else allowed_regions()
    location = getattr(job, "location", "") or ""
    desc = (getattr(job, "description", "") or "")[:_LOOKUP_CHARS]
    title = getattr(job, "title", "") or ""
    blob = "\n".join((title, location, desc))
    if _mentions_allowed(location, allowed):
        return None
    for m in _ONLY_RX.finditer(blob):
        ctx = blob[max(0, m.start() - 80):m.end() + 80]
        if _mentions_allowed(m.group(0), allowed) or _mentions_allowed(ctx, allowed):
            return None
        return f"Bölge kısıtı: \"{re.sub(r'\\s+', ' ', m.group(0)).strip()}\" (kabul edilen bölgeler: {', '.join(allowed)})"
    for rx in _RESIDE_RXS:
        m = rx.search(blob)
        if m:
            region = m.group(1).strip()
            if _mentions_allowed(region, allowed) or _mentions_allowed(location, allowed):
                return None
            return f"Bölge kısıtı: \"{re.sub(r'\\s+', ' ', m.group(0)).strip()[:120]}\" (kabul edilen bölgeler: {', '.join(allowed)})"
    return None


def is_prefilter_eval(ev: dict | None) -> bool:
    """ai_eval'i ön süzgeç mi yazdı? Yeni kayıtlarda `by`/`prefilter` alanı; eski biçimde
    score 0 + decision skip + "Bölge kısıtı:" gerekçesi."""
    ev = ev or {}
    if ev.get("by") == "prefilter" or ev.get("prefilter") is True:
        return True
    if ev.get("by"):
        return False
    reason = str(ev.get("reason") or (ev.get("reasons") or [""])[0] or "")
    return ev.get("decision") == "skip" and not ev.get("score") and reason.startswith("Bölge kısıtı")


def eval_for(reason: str) -> dict:
    return {"score": 0, "decision": "skip", "reasons": [reason], "reason": reason, "risks": [],
            "prefilter": True, "by": "prefilter", "evaluated_at": datetime.now(timezone.utc).isoformat()}


_JUNIOR_LEVELS = {"intern", "entry", "junior"}
# ASCII'ye indirilmiş (kıdemli->kidemli, müdür->mudur ...) başlıkla karşılaştırılır.
_SENIOR_RX = re.compile(
    r"(?<![a-z0-9])(?:(senior|sr\.?|lead|staff|principal|head of|manager|director|architect|vp)(?![a-z0-9])|"
    # Türkçe kökler: kelime başı + ek serbest (liderı, muduru, yoneticisi, kidemli'si ...)
    r"((?:kidemli|lider|mudur|yonetici|direktor)[a-z]*))")


def level_check(job, plan: dict | None) -> str | None:
    """Plan yalnız intern/entry/junior içeriyorsa ve başlık açıkça kıdemli seviye bildiriyorsa gerekçe."""
    levels = (plan or {}).get("levels") or []
    if not levels or not set(levels) <= _JUNIOR_LEVELS:
        return None
    from app.jobs.search_plan import ascii_fold

    title = ascii_fold(getattr(job, "title", "") or "").lower()
    m = _SENIOR_RX.search(title)
    return f"Seviye: {m.group(1) or m.group(2)}" if m else None


def apply_prefilter(jobs: list, allowed: list[str] | None = None, plan: dict | None = None) -> list:
    """Kısıtlı ilanları `skipped` yapıp ai_eval'e gerekçeyi yazar (yapay zekaya gitmez).
    Zaten karar verilmiş ya da kullanıcı işlemi görmüş (new dışı) ilanlara dokunmaz."""
    from app.jobs.models import JobStatus

    allowed = allowed if allowed is not None else allowed_regions()
    if plan is None:
        try:
            from app.jobs.search_plan import load_plan
            plan = load_plan()
        except Exception:  # noqa: BLE001
            plan = None
    out = []
    for j in jobs:
        status = getattr(j.status, "value", j.status)
        open_ = status == "new" and not (j.ai_eval or {}).get("decision")
        reason = (check(j, allowed) or level_check(j, plan)) if open_ else None
        out.append(j.model_copy(update={"status": JobStatus.SKIPPED, "ai_eval": eval_for(reason)}) if reason else j)
    return out
