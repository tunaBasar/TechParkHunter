"""Üslup örnek havuzu: `<DATA_DIR>/style_examples/` (repoya girmez).

Her örnek bir .txt dosyasıdır; ilk satır `Kaynak: <url>`. Örnekler yalnızca
üslup referansıdır: üretimde istemlere tam metin değil kısa üslup notları
girer ve üretilen metinle 8 kelimelik örtüşme varsa metin reddedilir.

`sources.json` herkese açık, insan yazımı örneklerin URL listesidir.
`fetch_examples()` bu sayfaları indirip metne çevirir (kullanıcının sunucusunda
bir kez çalıştırılır: `uv run python -m app.ai.style.examples`).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from app.platform.db import default_data_dir

DEFAULT_SOURCES = [
    {"url": "https://www.craftmyletter.com/blog/cover-letter-examples-that-got-interviews",
     "lang": "en", "note": "Somut proje ve ölçülebilir sonuçla açılan kısa mektuplar."},
    {"url": "https://offerflow.pro/blog/cover-letter-examples",
     "lang": "en", "note": "Metrikle açılış, şirkete özgü tek referans, 150 kelime altı."},
    {"url": "https://wensaresume.com/cover-letter-examples/software-engineer/",
     "lang": "en", "note": "Düz 'I'm applying for X' açılışı, deneyimi tek cümlede özetleme."},
    {"url": "https://rockstardeveloperuniversity.com/software-engineer-cover-letter/",
     "lang": "en", "note": "Kişiye hitap, staj projesini sonucuyla anlatma."},
    {"url": "https://owlapply.com/tr/kaynaklar/is-basvurusu-icin-ornek-on-yazilar",
     "lang": "tr", "note": "Kısa Türkçe ön yazı: yığın, ölçek, sayı, GitHub bağlantısı."},
    {"url": "https://cvhazirlama.cool/ozgecmis-ornekleri/stajyer-on-yazi-ornekleri",
     "lang": "tr", "note": "Doğru/yanlış örnekleri; ilanda geçen teknolojiyle eşleştirme."},
]


def examples_dir() -> Path:
    return default_data_dir() / "style_examples"


def load_examples(lang: str | None = None, directory: Path | None = None) -> list[str]:
    d = directory or examples_dir()
    if not d.exists():
        return []
    out = []
    for f in sorted(d.glob("*.txt")):
        head, _, body = f.read_text(encoding="utf-8").partition("\n\n")
        m = re.search(r"^Dil: *(\w*)", head, re.M)
        if lang and m and m.group(1) and m.group(1) != lang:
            continue
        out.append(body)
    return out


def style_notes(lang: str, directory: Path | None = None) -> str:
    """İsteme girecek kısa üslup notları (örnek metnin kendisi değil)."""
    d = directory or examples_dir()
    src = d / "sources.json"
    items = json.loads(src.read_text(encoding="utf-8")) if src.exists() else DEFAULT_SOURCES
    notes = [i["note"] for i in items if i.get("lang") == lang and i.get("note")]
    return " ".join(notes)


def _slug(url: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", url.lower().split("//", 1)[-1])[:80].strip("_")


async def fetch_examples(directory: Path | None = None, client=None) -> list[str]:
    import httpx

    from app.jobs.sources import html_to_text

    d = directory or examples_dir()
    d.mkdir(parents=True, exist_ok=True)
    src = d / "sources.json"
    if not src.exists():
        src.write_text(json.dumps(DEFAULT_SOURCES, ensure_ascii=False, indent=2), encoding="utf-8")
    items = json.loads(src.read_text(encoding="utf-8"))
    saved = []
    own = client is None
    client = client or httpx.AsyncClient(timeout=20, follow_redirects=True,
                                         headers={"User-Agent": "Mozilla/5.0"})
    try:
        for item in items:
            try:
                r = await client.get(item["url"])
                r.raise_for_status()
            except Exception:
                continue
            text = html_to_text(r.text)
            path = d / f"{_slug(item['url'])}.txt"
            path.write_text(f"Kaynak: {item['url']}\nDil: {item.get('lang', '')}\n\n{text}",
                            encoding="utf-8")
            saved.append(str(path))
    finally:
        if own:
            await client.aclose()
    return saved


if __name__ == "__main__":
    import asyncio

    print("\n".join(asyncio.run(fetch_examples())))
