"""Firma, kullanıcının aradığı işe uygun bir iş yapıyor mu? (scripts/relevance'tan taşındı)

Terimler çağırandan gelir (kampanyada kullanıcının Arama planı + Hayat Belgesi becerileri +
ek anahtar kelimeleri); burada kişiye özel değer yoktur. Ad, sektör, etiketler ve AÇIKLAMA
(detay sayfasındaki faaliyet alanı) birlikte değerlendirilir; adında yazılım geçmeyen ama
faaliyet alanı uyan firma elenmez. İsteğe bağlı olarak firmanın sitesi de okunur.
"""

from __future__ import annotations

import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Iterable

from app.campaign.textutil import fold_lower

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
SITE_PATHS = ("/hakkimizda", "/about", "/about-us", "/urunler", "/products", "/hizmetler", "/services")


def company_text(c: dict) -> str:
    tags = c.get("sector_tags") or []
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except ValueError:
            tags = [tags]
    return " ".join([str(c.get(k) or "") for k in ("name", "sector", "description")] + [str(t) for t in tags])


def has_info(c: dict) -> bool:
    """Ad dışında firma hakkında bir bilgi var mı?"""
    return bool(company_text({**c, "name": ""}).strip())


def term_hits(text: str, terms: Iterable[str]) -> set[str]:
    folded = fold_lower(text)
    out = set()
    for t in terms:
        ft = fold_lower(t)
        if ft and re.search(r"(?<![a-z0-9])" + re.escape(ft), folded):
            out.add(t)
    return out


def fetch_text(url: str) -> str:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=10) as r:
            html = r.read(400_000).decode("utf-8", "ignore")
    except Exception:
        return ""
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    return re.sub(r"<[^>]+>", " ", html)


def site_text(website: str, fetch: Callable[[str], str] = fetch_text) -> str:
    base = website.rstrip("/")
    if not base.startswith("http"):
        base = "https://" + base
    parts = [fetch(base)]
    for path in SITE_PATHS:
        if sum(len(p) for p in parts) > 60_000:
            break
        parts.append(fetch(base + path))
    return " ".join(parts)


def load_cache(path: Path | None) -> dict:
    if not path:
        return {}
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return {}


def classify(companies: list[dict], terms: Iterable[str], *, min_hits: int = 2,
             strong_name_words: Iterable[str] = (), fallback: Callable[[dict], bool] | None = None,
             fetch_site: bool = False, has_website: Callable[[dict], bool] | None = None,
             cache_path: Path | None = None, fetch: Callable[[str], str] = fetch_text,
             workers: int = 8, upper: Callable[[str], str] = str.upper) -> dict[str, dict]:
    """{id: {"relevant": bool, "why": str}}.

    Sıra: adında güçlü kelime -> ad+sektör+açıklamada `min_hits` terim -> (fetch_site) site metni
    -> fallback (yoksa ilgisiz)."""
    terms = list(terms)
    strong = list(strong_name_words)
    cache = load_cache(cache_path)
    result: dict[str, dict] = {}
    to_fetch = []
    for c in companies:
        name_up = upper(c.get("name", ""))
        if strong and any(k in name_up for k in strong):
            result[c["id"]] = {"relevant": True, "why": "adında aranan alan geçiyor"}
            continue
        hits = term_hits(company_text(c), terms)
        if len(hits) >= min_hits:
            result[c["id"]] = {"relevant": True, "why": ", ".join(sorted(hits)[:4])}
            continue
        if fetch_site and has_website and has_website(c):
            key = c["website"]
            if key in cache:
                site_hits = set(cache[key]) & set(terms) if cache[key] else set()
                site_hits |= hits
                result[c["id"]] = {"relevant": len(site_hits) >= min_hits,
                                   "why": "site: " + (", ".join(sorted(site_hits)[:4]) or "ilgili terim yok")}
            else:
                to_fetch.append((c, hits))
            continue
        ok = fallback(c) if fallback else False
        result[c["id"]] = {"relevant": ok, "why": "sadece ada göre (site yok)" if fallback else
                           ("ilgili terim yok" if not hits else ", ".join(sorted(hits)))}
    if to_fetch:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            texts = list(ex.map(lambda ch: site_text(ch[0]["website"], fetch), to_fetch))
        for (c, hits), text in zip(to_fetch, texts):
            if not text.strip():
                ok = fallback(c) if fallback else False
                result[c["id"]] = {"relevant": ok, "why": "site açılmadı, ada göre"}
                continue
            site_hits = term_hits(text, terms)
            cache[c["website"]] = sorted(site_hits)
            both = site_hits | hits
            result[c["id"]] = {"relevant": len(both) >= min_hits,
                               "why": "site: " + (", ".join(sorted(both)[:4]) or "ilgili terim yok")}
        if cache_path:
            Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
            Path(cache_path).write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
