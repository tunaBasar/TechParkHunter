"""Bir başvuru adresinin şüpheli olup olmadığına dair kontroller.

scripts/send_batch ve arayüzün mail önizlemesi aynı kuralları kullanır:
- Adresin alan adı ne firmanın web sitesinde ne de adında geçiyorsa (örn. site
  temasından kalma support@colorlib.com) muhtemelen firmaya ait değildir.
- Satış/destek/admin gibi adresler başvuru için uygun değildir (contact_finder.email_rank).
"""

import re
import unicodedata

from app.scraping.contact_finder import email_rank

_LEGAL = {"YAZILIM", "BILISIM", "TEKNOLOJI", "TEKNOLOJILERI", "ANONIM", "SIRKETI", "LIMITED",
          "SANAYI", "TICARET", "DANISMANLIK", "HIZMETLERI", "MUHENDISLIK", "SISTEMLERI"}

DOMAIN_MISMATCH = "e-posta alan adı firmayla eşleşmiyor"
ROLE_BAD = "satış/destek/admin adresi; İK ya da genel adres bul"


def name_tokens(name: str) -> list[str]:
    s = (name or "").replace("ı", "i").replace("İ", "I")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().upper()
    return [w.lower() for w in re.split(r"[^A-Z0-9]+", s) if len(w) >= 4 and w not in _LEGAL]


def is_domain_mismatch(email: str, company_name: str, website: str | None) -> bool:
    dom = (email or "").split("@")[-1].lower().replace("www.", "")
    site = (website or "").lower()
    brand_hit = any(t in dom.replace("-", "") for t in name_tokens(company_name))
    return not (dom in site or brand_hit)


def address_warnings(email: str, company_name: str, website: str | None) -> list[str]:
    """Gönderimden önce insanın bakması gereken uyarılar (boşsa sorun yok)."""
    warnings = []
    if is_domain_mismatch(email, company_name, website):
        warnings.append(DOMAIN_MISMATCH)
    if email_rank((email or "").lower()) == 3:
        warnings.append(ROLE_BAD)
    return warnings
