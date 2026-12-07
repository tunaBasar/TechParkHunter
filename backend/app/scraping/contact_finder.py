"""Web sitesi üzerinden şirket iletişim e-postası bulma.

Bir şirketin DB kaydında `contact_email` yoksa ama `website` alanı varsa, bu
modül şirketin web sitesini (ana sayfa + yaygın iletişim sayfası yolları)
Playwright ile ziyaret edip `mailto:` linklerinden gerçek bir e-posta adresi
çıkarmaya çalışır. Sonuç bulunamazsa None döner — hiçbir tahminde bulunulmaz.
"""

import re
from typing import Optional
from urllib.parse import urljoin, urlparse

from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright

from app.utils.logger import get_logger

logger = get_logger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

PAGE_TIMEOUT_MS = 15000

# Yaygın iletişim sayfası yolları (TR + EN). Ana sayfada mailto: bulunamazsa
# sırayla bu yollar denenir.
# İK adresi çoğunlukla kariyer sayfasında yazar; önce bunlara bakılır.
CAREER_PAGE_PATHS = [
    "/kariyer",
    "/insan-kaynaklari",
    "/career",
    "/careers",
    "/tr/kariyer",
]

CONTACT_PAGE_PATHS = [
    "/iletisim",
    "/iletisim.html",
    "/iletisime-gecin",
    "/bize-ulasin",
    "/contact",
    "/contact-us",
    "/contact.html",
    "/hakkimizda",
    "/about",
    "/about-us",
]

# Bazı sitelerde şablon/placeholder mail adresleri (örnek@ornek.com gibi)
# ya da webmaster/noreply gibi işe yaramaz adresler geçebilir; bunları ele.
IGNORED_LOCAL_PARTS = {"noreply", "no-reply", "webmaster", "postmaster", "example"}

EMAIL_REGEX = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")


# Adres türüne göre öncelik: 0 = İK/kariyer, 1 = genel, 2 = kişi/diğer,
# 3 = başvuru için uygun olmayan (satış, destek, admin...). Kasım 2026'da
# letstalk@testinium.com (satış formu) reddetti, admin@levelend.com.tr yoktu.
HR_WORDS = ("kariyer", "career", "ik", "hr", "insankaynak", "ik.", "jobs", "job", "cv",
            "basvuru", "recruit", "isealim", "ise-alim", "talent", "people")
GENERAL_WORDS = ("info", "bilgi", "iletisim", "contact", "hello", "merhaba", "office", "ofis",
                 "mail", "genel", "kurumsal", "corporate")
BAD_WORDS = ("sales", "satis", "destek", "support", "admin", "letstalk", "marketing",
             "pazarlama", "muhasebe", "accounting", "finance", "finans", "kvkk", "privacy",
             "mobile", "demo", "partner", "press", "basin", "abuse", "billing", "fatura",
             "teklif", "order", "siparis", "servis", "service", "help", "yardim", "tech",
             "teknik", "noc", "it@", "webadmin", "hostmaster")


def email_rank(email: str) -> int:
    local = email.split("@", 1)[0].lower()
    if any(local == w or local.startswith(w + ".") or local.startswith(w + "-") or w in local
           for w in HR_WORDS if len(w) > 2) or local in {"ik", "hr"}:
        return 0
    if any(w in local for w in BAD_WORDS) or any(w == local for w in ("it",)):
        return 3
    if any(local == w or local.startswith(w) for w in GENERAL_WORDS):
        return 1
    return 2


def _is_plausible_email(email: str) -> bool:
    local_part = email.split("@", 1)[0].lower()
    if local_part in IGNORED_LOCAL_PARTS:
        return False
    if "example.com" in email.lower() or "domain.com" in email.lower():
        return False
    return True


async def _extract_emails_from_page(page) -> list[str]:
    found: list[str] = []
    try:
        hrefs = await page.eval_on_selector_all(
            "a[href^='mailto:']", "els => els.map(el => el.getAttribute('href'))"
        )
    except Exception as exc:
        logger.debug(f"mailto extraction failed: {exc}")
        hrefs = []
    for href in hrefs:
        if not href:
            continue
        candidate = href.replace("mailto:", "").split("?")[0].strip()
        match = EMAIL_REGEX.search(candidate)
        if match and _is_plausible_email(match.group(0)):
            found.append(match.group(0).lower())
    try:
        body_text = await page.inner_text("body")
    except Exception:
        body_text = ""
    for match in EMAIL_REGEX.finditer(body_text or ""):
        if _is_plausible_email(match.group(0)):
            found.append(match.group(0).lower())
    return found


def _best(emails: list[str], site_host: str) -> Optional[str]:
    """Sitenin kendi alan adındaki adresleri öne alır, sonra türüne göre sıralar."""
    if not emails:
        return None
    host = site_host.lower().replace("www.", "")
    def key(e: str):
        dom = e.split("@")[-1]
        same = dom == host or host.endswith("." + dom) or dom.endswith("." + host)
        return (0 if same else 1, email_rank(e))
    return sorted(dict.fromkeys(emails), key=key)[0]


async def find_contact_email(website_url: str) -> Optional[str]:
    """Ana sayfa, kariyer sayfaları ve iletişim sayfalarındaki tüm adresleri
    toplar; İK/kariyer adresini, yoksa genel adresi (info@ gibi) seçer.
    Hiç adres bulamazsa None döner — tahmin yapılmaz."""

    if not website_url:
        return None

    parsed = urlparse(website_url)
    if not parsed.scheme:
        website_url = f"https://{website_url}"
        parsed = urlparse(website_url)

    base = f"{parsed.scheme}://{parsed.netloc}"
    collected: list[str] = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await browser.new_context(user_agent=USER_AGENT)
            page = await context.new_page()

            urls = [website_url] + [urljoin(base, x) for x in CAREER_PAGE_PATHS + CONTACT_PAGE_PATHS]
            for i, url in enumerate(urls):
                try:
                    await page.goto(url, wait_until="networkidle", timeout=PAGE_TIMEOUT_MS)
                    collected += await _extract_emails_from_page(page)
                except PlaywrightTimeoutError:
                    logger.debug(f"Timeout loading {url}")
                except Exception as exc:
                    logger.debug(f"Failed to load {url}: {exc}")
                best = _best(collected, parsed.netloc)
                if best and email_rank(best) == 0:
                    break  # İK adresi bulundu, daha fazla gezmeye gerek yok
                # Kariyer sayfaları bittiyse ve genel bir adres varsa yeterli.
                if best and email_rank(best) == 1 and i >= len(CAREER_PAGE_PATHS):
                    break
            return _best(collected, parsed.netloc)
        finally:
            await browser.close()
