"""Web sitesi kayıtlı olmayan firmalar için alan adı tahmini (scripts/guess_websites'tan taşındı).

Firma adından marka kelimesi çıkarılır, <marka>.com.tr / .com / ... denenir ve yalnızca açılan
sayfada marka adı geçiyor ve sayfa Türkçe bir şirket sitesine benziyorsa kabul edilir.
Emin olunamayan boş kalır. `fetch` enjekte edilebilir (testler ağa çıkmaz).
"""

from __future__ import annotations

import re
import time
import urllib.request
from typing import Callable, Iterable

from app.campaign.textutil import ascii_slug

TLDS = [".com.tr", ".com", ".net", ".io", ".ai", ".tech", ".co"]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
# Çok genel marka kelimeleri: bunlarla tahmin yapılmaz (yanlış şirkete gitme riski).
TOO_GENERIC = {"data", "ceo", "meta", "norm", "soho", "pointer", "ted", "large", "level",
               "drama", "the", "yes", "time", "room", "ege", "pia", "global", "nh", "12",
               "dijital", "digital", "delta", "nature", "patron", "lime", "mage", "zentech",
               "cevher", "arete", "yada", "metadata", "innovia", "iber", "cntr", "dmed",
               "vinter", "ennova", "meha", "polisome", "smart", "akilli", "teknoloji", "tech",
               "soft", "sistem", "inovasyon", "merkez", "proje", "nesan", "ruff"}
# Sayfa Türkçe bir şirket sitesi mi? (yabancı sitelerde marka kelimesi tesadüfen geçebilir)
TR_MARKERS = ("hakkimizda", "iletisim", "turkiye", "teknopark", "teknokent", "anonim", "sirketi")

Fetch = Callable[[str], "str | None"]
FETCH_DEADLINE = 20.0  # sn: yavaş akan sunucu toplamda bundan uzun tutamaz
MAX_BYTES = 300_000


def fetch(url: str) -> str | None:
    """Sayfanın ilk 300 KB'si; hata, 4xx/5xx ya da toplam süre aşımında elde edilen kısım ya da None."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        start = time.monotonic()
        with urllib.request.urlopen(req, timeout=10) as r:
            if r.status >= 400:
                return None
            chunks, size = [], 0
            while size < MAX_BYTES and time.monotonic() - start < FETCH_DEADLINE:
                b = r.read1(min(16_384, MAX_BYTES - size))  # tek okuma: yavaş akan sunucuda da süre denetlenir
                if not b:
                    break
                chunks.append(b)
                size += len(b)
            return b"".join(chunks).decode("utf-8", "ignore") or None
    except Exception:
        return None


def brands_of(name: str) -> list[str]:
    from app.ai.email_template_v2 import short_company_name

    short = short_company_name(name)
    first = ascii_slug(short.split()[0]) if short else ""
    whole = ascii_slug(short)
    out = []
    for cand in (whole, first):
        if len(cand) >= 4 and cand not in TOO_GENERIC and cand not in out:
            out.append(cand)
    return out


def check_one(brand: str, *, fetch: Fetch = fetch, markers: Iterable[str] = TR_MARKERS) -> str | None:
    markers = tuple(markers)
    for tld in TLDS:
        for host in (f"www.{brand}{tld}", f"{brand}{tld}"):
            html = fetch(f"https://{host}")
            if not html:
                continue
            text = ascii_slug(re.sub(r"<[^>]+>", " ", html[:200_000]))
            turkish = tld.endswith(".tr") or any(m in text for m in markers)
            if brand in text and turkish:
                return f"https://{host}"
            break  # alan adı açıldı ama marka geçmiyor: bu TLD'yi bırak
    return None


def check(brands: list[str], *, fetch: Fetch = fetch, markers: Iterable[str] = TR_MARKERS) -> str | None:
    for brand in brands:
        url = check_one(brand, fetch=fetch, markers=markers)
        if url:
            return url
    return None


def guess(name: str, *, fetch: Fetch = fetch, extra_markers: Iterable[str] = ()) -> str | None:
    """Firma adından doğrulanmış site adresi ya da None. `extra_markers`: ör. parkın şehri."""
    markers = TR_MARKERS + tuple(ascii_slug(m) for m in extra_markers if m)
    return check(brands_of(name), fetch=fetch, markers=markers)
