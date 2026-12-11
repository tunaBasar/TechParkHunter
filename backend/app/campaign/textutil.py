"""Firma adı / alan adı yardımcıları (scripts/import_park ve guess_websites'tan taşındı)."""

from __future__ import annotations

import re
import unicodedata

EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
SOCIAL = ("facebook.", "twitter.", "x.com", "instagram.", "linkedin.", "youtube.",
          "google.", "wa.me", "whatsapp", "themeforest", "wordpress.", "apple.com",
          "goo.gl", "t.me", "tiktok", "gov.tr", "edu.tr")
LEGAL = {"A", "S", "AS", "LTD", "STI", "ANONIM", "LIMITED", "SIRKETI", "SAN", "TIC",
         "VE", "SANAYI", "TICARET", "YAZILIM", "BILISIM", "TEKNOLOJI", "TEKNOLOJILERI",
         "ARGE", "AR", "GE", "DANISMANLIK", "MUHENDISLIK", "HIZMETLERI", "INC", "LLC"}


def fold(s: str) -> str:
    s = (s or "").replace("ı", "i").replace("İ", "I")
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()


def fold_lower(s: str) -> str:
    return re.sub(r"\s+", " ", fold(s).lower()).strip()


def slugify(s: str) -> str:
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", fold(s).lower())).strip("_")


def ascii_slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(text).lower())


def tokens(name: str) -> list[str]:
    out = []
    for w in re.split(r"[^A-Za-z0-9]+", fold(name).upper()):
        if len(w) >= 4 and w not in LEGAL:
            out.append(w.lower())
    return out


def domain_matches(host: str, name: str) -> bool:
    host = host.lower().replace("www.", "").replace("-", "")
    return any(t in host for t in tokens(name)[:3])
