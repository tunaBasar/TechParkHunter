"""Firma kayıtlarının site doğrulama alanları: yazma, okuma, yeniden doğrulama, kuyruk denetimi.

Firma satırları ortak listede ve her kullanıcının DB'sinde tutulur (scan._company_dbs); doğrulama
alanları hepsine aynı yazılır. Teknokentin kendi listesinden gelen site doğrulanmış sayılır,
alan adı tahmini ya da aramayla bulunan site app/campaign/verify.py puanıyla denetlenir,
kullanıcının onayladığı ya da elle girdiği değer (`user`) doğrulanmış sayılır ve ezilmez.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
from pathlib import Path
from typing import Callable

from app.campaign import verify

log = logging.getLogger(__name__)
TRUSTED = ("list", "user")
LIST_REASON = "Teknokent listesinden"
USER_REASON = "Kullanıcı onayladı"
VERIFY_CONCURRENCY = 6
UNVERIFIED_HOLD = ("Alıcı adresi doğrulanmamış bir siteden geldi ({site}). Kampanya'da siteyi onayla ya da "
                   "adresi düzelt, sonra yeniden onayla.")
UNVERIFIED_WARNING = "doğrulanmamış site: alıcı adresi bu siteden çıkarıldı ({site})"
UNVERIFIED_REJECT = "Alıcı doğrulanmamış bir siteden; önce siteyi onayla ya da adresi düzelt."


def _dbs() -> list[str]:
    from app.campaign.scan import _company_dbs

    return [p for p in _company_dbs() if Path(p).exists()]


def set_fields(company_id: str, fields: dict, *, only_if: str = "") -> None:
    """Ortak listede ve her kullanıcıda firma alanlarını yazar. `only_if`: ek WHERE koşulu."""
    from app.platform.db import open_conn
    from app.storage.db import ensure_company_columns

    allowed = {"website", "contact_email", "website_source", "website_verified", "website_confidence",
               "website_reasons", "email_warning"}
    vals = {}
    for k, v in fields.items():
        assert k in allowed, k
        vals[k] = json.dumps(v, ensure_ascii=False) if k == "website_reasons" else (
            None if v is None else int(v) if k == "website_verified" else v)
    sets = ", ".join(f"{k}=?" for k in vals)
    for path in _dbs():
        conn = open_conn(path)
        try:
            ensure_company_columns(conn)
            conn.execute(f"UPDATE companies SET {sets}, updated_at=CURRENT_TIMESTAMP WHERE id=?"
                         + (f" AND ({only_if})" if only_if else ""), [*vals.values(), company_id])
            conn.commit()
        except sqlite3.OperationalError:  # tablo yoksa
            pass
        finally:
            conn.close()


def get(company_id: str) -> dict | None:
    from app.campaign import parks

    return next((c for c in parks.user_companies() if str(c["id"]) == str(company_id)), None)


def reasons_of(c: dict) -> list[str]:
    raw = c.get("website_reasons") or ""
    try:
        out = json.loads(raw) if raw else []
    except ValueError:
        out = [raw]
    return [str(x) for x in out] if isinstance(out, list) else [str(out)]


def verified_flag(c: dict) -> bool | None:
    v = c.get("website_verified")
    return None if v is None or v == "" else bool(int(v))


def is_unverified(c: dict) -> bool:
    """Sitesi denetlenip doğrulanmamış (NULL: henüz denetlenmedi, engellemez)."""
    return verified_flag(c) is False and (c.get("website_source") or "") not in TRUSTED


def public(c: dict, park_names: dict | None = None) -> dict:
    conf = c.get("website_confidence")
    return {"id": c["id"], "name": c["name"], "source": c.get("source") or "",
            "park_name": (park_names or {}).get(c.get("source"), c.get("source") or ""),
            "website": c.get("website") or "", "website_source": c.get("website_source") or "",
            "website_verified": verified_flag(c), "website_confidence": None if conf is None else float(conf),
            "website_reasons": reasons_of(c), "contact_email": c.get("contact_email") or "",
            "email_warning": c.get("email_warning") or ""}


# ---- kayıt ----

def save_result(company_id: str, website: str, source: str, result: dict) -> None:
    set_fields(company_id, {"website": website, "website_source": source,
                            "website_verified": result["verified"], "website_confidence": result["confidence"],
                            "website_reasons": result["reasons"]})


def mark_trusted(company_id: str, source: str) -> None:
    set_fields(company_id, {"website_source": source, "website_verified": True, "website_confidence": 1.0,
                            "website_reasons": [LIST_REASON if source == "list" else USER_REASON]})


def refresh_email_warning(c: dict) -> str:
    w = verify.email_warning(c.get("contact_email") or "", c.get("website") or "")
    if w != (c.get("email_warning") or ""):
        set_fields(c["id"], {"email_warning": w})
    return w


def apply_list_sites(found: list) -> int:
    """Taramada teknokent listesinden gelen siteleri doğrulanmış işaretler. Kayıtta tahminle bulunmuş
    (kullanıcının onaylamadığı) başka bir site varsa listedeki site onun yerine geçer."""
    from app.campaign import parks

    by_id = {str(c["id"]): c for c in parks.user_companies()}
    n = 0
    for f in found:
        site = (getattr(f, "website", None) or "").strip()
        if not site or site == "#":
            continue
        cur = by_id.get(str(f.id))
        if cur is None:
            continue
        src = cur.get("website_source") or ""
        if src == "user":
            continue
        if (cur.get("website") or "").strip() != site:
            if src == "list" or not (src in ("domain_guess", "search")
                                     or verify.looks_guessed(cur.get("website") or "", cur["name"])):
                continue
            set_fields(cur["id"], {"website": site})
            cur = {**cur, "website": site}
        if src != "list" or verified_flag(cur) is not True:
            mark_trusted(cur["id"], "list")
            n += 1
        refresh_email_warning(cur)
    return n


def classify_source(c: dict) -> str:
    """Kaynağı bilinmeyen eski kayıt için tahmin: tahmin biçimindeyse domain_guess, değilse list."""
    src = c.get("website_source") or ""
    if src:
        return src
    return "domain_guess" if verify.looks_guessed(c.get("website") or "", c["name"]) else "list"


def check_company(c: dict, park: dict, *, fetch=None, force: bool = False) -> dict:
    """Tek firmanın sitesini denetler ve yazar (kullanıcı kaydı ezilmez). Güncel alanları döndürür."""
    site = (c.get("website") or "").strip()
    src = classify_source(c)
    if not site or site == "#" or src == "user":
        return {**c, "website_source": src}
    if src == "list":
        if force or verified_flag(c) is not True or c.get("website_source") != "list":
            mark_trusted(c["id"], "list")
        out = {**c, "website_source": "list", "website_verified": 1, "website_confidence": 1.0,
               "website_reasons": json.dumps([LIST_REASON], ensure_ascii=False)}
    else:
        res = verify.verify_site(site, c, park, fetch=fetch)
        save_result(c["id"], site, src, res)
        out = {**c, "website_source": src, "website_verified": int(res["verified"]),
               "website_confidence": res["confidence"], "website_reasons": json.dumps(res["reasons"], ensure_ascii=False)}
    out["email_warning"] = refresh_email_warning(out)
    return out


async def reverify(slugs: list[str] | None, on_progress: Callable[[int, int], None] = lambda d, t: None,
                   cancelled: Callable[[], bool] = lambda: False, *, fetch=None,
                   only_unchecked: bool = False) -> dict:
    """Seçili (boşsa tüm) parklardaki siteli firmaları yeniden denetler. Özet sayılar döner.
    `only_unchecked`: yalnız henüz denetlenmemişler (yarıda kalan çalıştırmayı sürdürmek için)."""
    from app.campaign import parks

    by_slug = {p["slug"]: p for p in parks.all_parks()}
    todo = [c for c in parks.user_companies(list(slugs) if slugs else None)
            if (c.get("website") or "").strip() not in ("", "#") and (c.get("website_source") or "") != "user"
            and not (only_unchecked and verified_flag(c) is not None)]
    total, done = len(todo), 0
    stats = {"checked": 0, "verified": 0, "unverified": 0, "email_warnings": 0}
    on_progress(0, total)
    sem = asyncio.Semaphore(VERIFY_CONCURRENCY)

    async def one(c):
        nonlocal done
        async with sem:
            if cancelled():
                return
            park = by_slug.get(c["source"]) or {"slug": c["source"], "name": c["source"], "city": ""}
            try:
                r = await asyncio.to_thread(check_company, c, park, fetch=fetch, force=True)
            except Exception:  # noqa: BLE001  tek firmanın hatası işi durdurmaz
                log.exception("Site doğrulaması hata verdi: %s", c["id"])
                r = None
            if r is not None:
                stats["checked"] += 1
                stats["verified" if verified_flag(r) else "unverified"] += 1
                stats["email_warnings"] += bool(r.get("email_warning"))
            done += 1
            on_progress(done, total)

    await asyncio.gather(*(one(c) for c in todo))
    return stats


# ---- kuyruk ----

def status_map(company_ids) -> dict[str, dict]:
    """Kuyruk öğelerinin firmaları (tek okumada)."""
    from app.campaign import parks

    ids = {str(i) for i in company_ids if i}
    if not ids:
        return {}
    return {str(c["id"]): c for c in parks.user_companies() if str(c["id"]) in ids}


def recipient_unverified(item: dict, comp: dict | None) -> bool:
    """Alıcı adresi doğrulanmamış bir siteden mi geldi (adres firmanın kaydındaki adresle aynı)?"""
    if not comp or item.get("type") != "email" or not is_unverified(comp):
        return False
    return (item.get("to_addr") or "").strip().lower() == (comp.get("contact_email") or "").strip().lower()


def main(argv: list[str] | None = None) -> int:
    """Bir kerelik yeniden doğrulama (uygulama açık olmasa da):
    uv run python -m app.campaign.companies [park_slug ...]  (park verilmezse tüm parklar)."""
    import argparse
    import sys

    from app.platform import tenancy

    ap = argparse.ArgumentParser(description="Teknokent firma sitelerini yeniden doğrular.")
    ap.add_argument("slugs", nargs="*", help="park kısa adları (boşsa tümü)")
    ap.add_argument("--unchecked", action="store_true", help="yalnız henüz denetlenmemiş firmalar")
    args = ap.parse_args(argv)

    def prog(done: int, total: int) -> None:
        if done == total or done % 25 == 0:
            print(f"{done}/{total}", file=sys.stderr, flush=True)

    tenancy.init_shared()
    with tenancy.use_user(1):
        stats = asyncio.run(reverify(args.slugs or None, prog, only_unchecked=args.unchecked))
    print(f"{stats['checked']} site denetlendi, {stats['verified']} doğrulandı, {stats['unverified']} doğrulanmadı, "
          f"{stats['email_warnings']} e-posta uyarısı.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
