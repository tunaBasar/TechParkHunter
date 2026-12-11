"""Kampanya ayarları (`campaign_settings`, kullanıcı ayarı). Koda gömülü şehir/sektör yok.

Kayıtlı değer yoksa varsayılan Arama planından türetilir: ofis şehirleri plandaki yerinde/her
biçim yerler, uzaktan plandaki uzaktan yer varsa açık. Anahtar kelimeler her zaman plan +
Hayat Belgesi becerileri + kullanıcının ek kelimeleri.
"""

from __future__ import annotations

import re
from typing import Any

from app.campaign.textutil import fold_lower

KEY = "campaign_settings"
MAX_CITIES = 20
MAX_KEYWORDS = 30
MAX_LEN = 80
EDITABLE = ("cities_office", "allow_remote", "sector_filter", "extra_keywords")
# Rol kelimeleri sektör söylemez: "Backend Developer" -> "backend" eşleşir, "developer" eşleşmez.
ROLE_WORDS = {"developer", "engineer", "gelistirici", "muhendis", "muhendisi", "muhendisligi",
              "intern", "internship", "stajyer", "staj", "junior", "senior", "uzman", "uzmani",
              "specialist", "uzmanligi", "sorumlu", "sorumlusu", "asistan", "assistant", "yonetici",
              "manager", "lead", "kidemli", "yeni", "mezun", "graduate", "entry", "level", "remote",
              "uzaktan", "hibrit", "hybrid", "pozisyon", "position", "calisan", "eleman", "personel"}


class CampaignSettingsError(ValueError):
    pass


def _str_list(v: Any, label: str, limit: int) -> list[str]:
    if not isinstance(v, list):
        raise CampaignSettingsError(f"{label} bir liste olmalı.")
    out: list[str] = []
    for x in v:
        if not isinstance(x, str) or not x.strip():
            raise CampaignSettingsError(f"{label} içinde boş ya da metin olmayan değer var.")
        x = " ".join(x.split())
        if len(x) > MAX_LEN:
            raise CampaignSettingsError(f"{label} öğeleri en fazla {MAX_LEN} karakter olabilir.")
        if x.lower() not in {y.lower() for y in out}:
            out.append(x)
    if len(out) > limit:
        raise CampaignSettingsError(f"{label} en fazla {limit} öğe olabilir.")
    return out


def validate(v: Any) -> dict | None:
    """PUT /api/settings için. None: varsayılana dön. Hata: CampaignSettingsError."""
    if v is None:
        return None
    if not isinstance(v, dict):
        raise CampaignSettingsError("campaign_settings bir nesne olmalı.")
    cur = effective()
    out = {k: cur[k] for k in EDITABLE}
    if "cities_office" in v:
        out["cities_office"] = _str_list(v["cities_office"], "Ofis şehirleri", MAX_CITIES)
    if "extra_keywords" in v:
        out["extra_keywords"] = _str_list(v["extra_keywords"], "Ek anahtar kelimeler", MAX_KEYWORDS)
    for k in ("allow_remote", "sector_filter"):
        if k in v:
            if not isinstance(v[k], bool):
                raise CampaignSettingsError(f"{k} true ya da false olmalı.")
            out[k] = v[k]
    return out


def defaults() -> dict:
    from app.jobs.search_plan import get_plan

    plan = get_plan()
    places = plan.get("places") or []
    cities = []
    for p in places:
        if p.get("mode") in ("office", "any") and p.get("name") and p["name"] not in cities:
            cities.append(p["name"])
    return {"cities_office": cities, "allow_remote": any(p.get("mode") == "remote" for p in places),
            "sector_filter": True, "extra_keywords": []}


def life_skills() -> list[str]:
    """Hayat Belgesi'nde geçen beceriler (ATS beceri sözlüğünün etiketleri)."""
    try:
        from app.ats.engine import extract_skills, load_skills
        from app.knowledge.store import full_text

        text = full_text()
    except Exception:
        return []
    if not text.strip():
        return []
    skills = load_skills()
    return sorted({skills[k].label for k in extract_skills(text, implied=False) if k in skills})


def keywords(stored: dict | None = None) -> list[str]:
    from app.jobs.search_plan import get_plan

    extra = (stored or {}).get("extra_keywords") or []
    out: list[str] = []
    for k in list(get_plan().get("keywords") or []) + life_skills() + list(extra):
        if k.lower() not in {x.lower() for x in out}:
            out.append(k)
    return out


def match_terms(kws: list[str]) -> list[str]:
    """Firma metninde aranacak terimler: kelime öbeğinin kendisi + rol olmayan anlamlı kelimeleri."""
    out: list[str] = []
    for k in kws:
        cands = [k] + [w for w in re.split(r"[^\w+#.]+", k) if w]
        for c in cands:
            f = fold_lower(c).strip(".")
            if f in ROLE_WORDS or (len(f) < 3 and not re.search(r"[+#]", f)):
                continue  # "go", "ai" gibi kısa kelimeler başka kelimelerin içinde de geçer
            if f not in out:
                out.append(f)
    return out


def effective() -> dict:
    from app.platform.settings import get_setting

    stored = get_setting(KEY, None)
    base = defaults()
    customized = isinstance(stored, dict)
    if customized:
        base.update({k: stored[k] for k in EDITABLE if k in stored})
    return {**base, "keywords": keywords(base), "customized": customized}
