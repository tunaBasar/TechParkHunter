"""Kampanya taslaklarını hazırlar (scripts/send_batch prepare mantığı, kullanıcı ayarlarıyla).

Seçilen parkların firmalarından, süzgeçlerden geçenler için şablonlu e-posta taslağı
mevcut Onay kuyruğuna (`outreach_queue`, type email, campaign=<slug>) düşer. Hiçbir şey
gönderilmez; gönderim kullanıcı onayından sonra sınırlı gönderici ile yapılır.
"""

from __future__ import annotations

import re
from pathlib import Path

REASONS = ("no_email", "bounced", "already_emailed", "applied", "suspicious", "out_of_city", "irrelevant")
REASON_LABELS = {
    "no_email": "geçerli adres yok",
    "bounced": "geri dönmüş adres",
    "already_emailed": "daha önce yazıldı",
    "applied": "aynı firmaya başvuruldu",
    "suspicious": "şüpheli adres",
    "out_of_city": "şehir dışı",
    "irrelevant": "ilgisiz sektör",
}
EMAIL_OK = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
MAX_LIMIT = 200


def _applied_names() -> set[str]:
    from app.platform import applications as apps

    try:
        rows = apps.list_applications()
    except Exception:
        return set()
    return {apps.normalize_company(r.get("company") or "") for r in rows if r.get("company")}


def _company_keys(name: str) -> set[str]:
    from app.ai.email_template_v2 import short_company_name
    from app.platform.applications import normalize_company

    return {normalize_company(name), normalize_company(short_company_name(name))} - {""}


def skip_reason(c: dict, *, park: dict, cfg: dict, terms: list[str], bounced: set[str],
                sent_emails: set[str], sent_ids: set[str], applied_names: set[str],
                queued: callable) -> str | None:
    """Firmanın neden taslağa girmediği (REASONS'tan biri) ya da None."""
    from app.campaign import relevance
    from app.campaign.textutil import fold_lower
    from app.email.checks import address_warnings

    email = (c.get("contact_email") or "").strip().lower()
    if not email or not EMAIL_OK.match(email):
        return "no_email"
    if email in bounced:
        return "bounced"
    if email in sent_emails or c["id"] in sent_ids or queued(c, email):
        return "already_emailed"
    if (c.get("application_status") or "not_applied") != "not_applied" or (_company_keys(c["name"]) & applied_names):
        return "applied"
    if address_warnings(email, c["name"], c.get("website")):
        return "suspicious"
    city = fold_lower(park.get("city") or "")
    offices = {fold_lower(x) for x in cfg.get("cities_office") or []}
    if not cfg.get("allow_remote") and not (city and city in offices):
        return "out_of_city"
    if cfg.get("sector_filter") and terms and relevance.has_info(c):
        # Ad dışında bilgi yoksa (faaliyet alanı boş) sektör bilinmiyor: elenmez, kullanıcı onayda görür.
        if not relevance.term_hits(relevance.company_text(c), terms):
            return "irrelevant"
    return None


class Selection:
    """Süzgeçten geçen adaylar ve taslak üretimi için gereken bağlam."""

    def __init__(self, candidates, skipped, profile, cv, cfg):
        self.candidates: list[tuple[dict, dict]] = candidates  # (firma, park)
        self.skipped: dict[str, int] = skipped
        self.profile = profile
        self.cv: Path = cv
        self.cfg = cfg


def select(slugs: list[str], limit: int = 20) -> Selection:
    """Süzgeçler (kullanıcı ayarından). Hata: template.TemplateError, ValueError (bilinmeyen park)."""
    from app.campaign import config, parks, template
    from app.config import settings
    from app.email.history import load_address_file, load_sent_history
    from app.outreach import store
    from app.platform.applications import normalize_company

    limit = max(1, min(int(limit or 20), MAX_LIMIT))
    by_slug = {p["slug"]: p for p in parks.all_parks()}
    unknown = [s for s in slugs if s not in by_slug]
    if unknown:
        raise ValueError(f"Bilinmeyen teknokent: {', '.join(unknown)}")
    cfg = config.effective()
    profile = template.load_profile(cfg)
    cv = Path(settings.CV_PATH).expanduser()
    profile.has_cv = cv.exists()
    terms = config.match_terms(cfg["keywords"])
    outbox = Path(settings.DATA_DIR) / "outbox"
    sent_emails, sent_ids = load_sent_history(outbox)
    sent_emails |= store.sent_addresses()
    bounced = parks.bounced_addresses() | load_address_file(outbox / "hold.txt")  # bekletilenler de önerilmez
    applied_names = _applied_names()

    def queued(c: dict, email: str) -> bool:
        return bool(store.duplicate_exists("email", address=email, company_key=normalize_company(c["name"])))

    skipped = {r: 0 for r in REASONS}
    out: list[tuple[dict, dict]] = []
    seen: set[str] = set()
    for c in parks.user_companies(list(slugs)):
        if len(out) >= limit:
            break
        park = by_slug[c["source"]]
        why = skip_reason(c, park=park, cfg=cfg, terms=terms, bounced=bounced, sent_emails=sent_emails,
                          sent_ids=sent_ids, applied_names=applied_names, queued=queued)
        email = (c.get("contact_email") or "").strip().lower()
        if why is None and email in seen:
            why = "already_emailed"
        if why:
            skipped[why] += 1
            continue
        seen.add(email)
        out.append((c, park))
    return Selection(out, skipped, profile, cv, cfg)


def create_draft(c: dict, park: dict, subject: str, body: str, *, cv: Path, has_cv: bool,
                 source: str, review: dict | None = None) -> int | None:
    """Onay kuyruğuna kampanya taslağı (gönderilmez). Aynı firma için ikinci taslak açılmaz: None."""
    from app.outreach import store
    from app.platform.applications import normalize_company

    warnings = [] if has_cv else ["Ana CV yüklü değil; mail eksiz gider."]
    if review and not review.get("ok"):
        warnings.append("İnceleme sorun buldu: " + "; ".join(review.get("issues") or [])[:300])
    return store.create_item({
        "type": "email", "company": c["name"], "company_key": normalize_company(c["name"]),
        "tk_company_id": c["id"], "to_addr": (c.get("contact_email") or "").strip().lower(),
        "subject": subject, "body": body, "attachment": str(cv) if has_cv else "", "lang": "tr",
        "dedupe_key": f"campaign:{c['id']}", "campaign": park["slug"], "draft_source": source,
        "review": review, "warnings": warnings,
    })


def template_sample(sel: Selection) -> dict:
    """Şablon onayı penceresi için bir aday firmayla doldurulmuş örnek."""
    from app.campaign import template

    if sel.candidates:
        c, park = sel.candidates[0]
        subject, body = template.build(sel.profile, c["name"], park["name"], park.get("city") or "")
    else:
        subject, body = template.build(sel.profile, "Örnek Firma", "", "")
    return {"subject": subject, "body": body}


def prepare_template(sel: Selection) -> dict:
    """Şablonla (yapay zekasız) taslaklar. {prepared, ids, skipped}."""
    from app.campaign import template

    ids: list[int] = []
    skipped = dict(sel.skipped)
    for c, park in sel.candidates:
        subject, body = template.build(sel.profile, c["name"], park["name"], park.get("city") or "")
        iid = create_draft(c, park, subject, body, cv=sel.cv, has_cv=sel.profile.has_cv, source="template")
        if iid is None:
            skipped["already_emailed"] += 1
        else:
            ids.append(iid)
    return {"mode": "template", "prepared": len(ids), "ids": ids, "skipped": skipped}


def prepare(slugs: list[str], limit: int = 20) -> dict:
    """Şablonla hazırlar (betik ve yapay zekasız yol)."""
    return prepare_template(select(slugs, limit))
