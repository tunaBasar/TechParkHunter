"""Bozuk ilan kayıtlarını onarır (idempotent, silme yok).

    uv run python -m scripts.repair_jobs                  # kuru çalışma: yalnız sayılar
    uv run python -m scripts.repair_jobs --apply          # yazar
    uv run python -m scripts.repair_jobs --apply --user 2 --limit 30

Yapılanlar (her kullanıcı kendi veritabanında):
1. Başlığı CTA ("İlanı görüntüle") ya da yer tutucu olan alarm ilanları: kaynak e-posta
   saklanmadığı için yeniden ayrıştırılamaz. Kariyer.net ise sayfadan başlık aranır
   (robots.txt izin veriyorsa); olmazsa ilan `skipped` yapılıp gerekçe ai_eval'e yazılır.
2. Kariyer.net'te açıklaması boş ilanlar zenginleştirilir (tek istek, nazik hız); düzelenlerin
   eski "ilan metni boş" kararı silinir ki yeniden değerlendirilsin.
3. Bölge kısıtlı ("US Only" vb.) yeni ilanlar ön süzgeçten geçirilir.
Yalnızca status='new' ve kararı olmayan ilanlara dokunulur; başvurulmuş ilanlar atlanır.
"""

from __future__ import annotations

import argparse
import asyncio
import json

import aiosqlite

from app.alerts import enrich
from app.alerts.parser import is_cta
from app.alerts.service import MISSING_TITLE, has_real_title
from app.jobs import prefilter
from app.jobs.models import JobStore
from app.platform import tenancy

ALERT_SOURCES = {"indeed", "kariyernet", "linkedin", "youthall"}


def _is_alert(j) -> bool:
    return j.source in ALERT_SOURCES or "gmail-alarm" in (j.tags or [])


async def _set(db_path: str, job_id: str, fields: dict) -> None:
    sets = ", ".join(f"{k} = ?" for k in fields)
    async with aiosqlite.connect(db_path) as db:
        await db.execute(f"UPDATE jobs SET {sets}, updated_at = datetime('now') WHERE id = ?",
                         [*fields.values(), job_id])
        await db.commit()


async def run_user(limit: int, apply: bool, enricher=enrich.enrich_kariyernet) -> dict:
    from app.config import settings

    store = JobStore(settings.DATABASE_URL)
    await store.init()
    jobs, _ = await store.list(limit=100000)
    rep = {"scanned": len(jobs), "bad_title": 0, "title_fixed": 0, "hidden_no_title": 0,
           "kariyer_empty": 0, "enriched": 0, "reeval_reset": 0, "region_filtered": 0,
           "applied": apply, "details": []}
    allowed = prefilter.allowed_regions()
    todo_enrich = 0
    for j in jobs:
        if getattr(j.status, "value", j.status) != "new":
            continue
        cur = j
        bad = _is_alert(j) and not has_real_title(j.title)
        empty_kr = j.source == "kariyernet" and not (j.description or "").strip()
        rep["bad_title"] += bad
        rep["kariyer_empty"] += empty_kr
        if (bad or empty_kr) and j.source == "kariyernet" and todo_enrich < limit:
            todo_enrich += 1
            if apply:
                new = await asyncio.to_thread(enricher, j)
                upd = {}
                if (new.description or "").strip() and not (j.description or "").strip():
                    upd["description"] = new.description
                    rep["enriched"] += 1
                for f in ("company", "location"):
                    if getattr(new, f) and not getattr(j, f):
                        upd[f] = getattr(new, f)
                if bad and has_real_title(new.title):
                    upd["title"] = new.title
                    rep["title_fixed"] += 1
                    bad = False
                if upd:
                    if "description" in upd and (j.ai_eval or {}).get("decision"):
                        upd["ai_eval"] = "{}"  # boş metne verilmiş eski karar geçersiz
                        rep["reeval_reset"] += 1
                    await _set(store.db_path, j.id, upd)
                    cur = await store.get(j.id) or j
        if bad:
            rep["hidden_no_title"] += 1
            if apply:
                reason = "Başlığı çıkarılamayan alarm ilanı (kaynak e-posta saklanmadığından onarılamadı)."
                await store.update(j.id, {"status": "skipped", "ai_eval": prefilter.eval_for(reason)
                                          | {"prefilter": False}})
            continue
        if not (cur.ai_eval or {}).get("decision"):
            reason = prefilter.check(cur, allowed)
            if reason:
                rep["region_filtered"] += 1
                rep["details"].append({"job_id": j.id, "title": cur.title, "reason": reason})
                if apply:
                    await store.update(j.id, {"status": "skipped", "ai_eval": prefilter.eval_for(reason)})
    return rep


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="değişiklikleri yaz (varsayılan: kuru çalışma)")
    ap.add_argument("--user", type=int, help="yalnız bu kullanıcı kimliği")
    ap.add_argument("--limit", type=int, default=30, help="kullanıcı başına en çok Kariyer.net isteği")
    args = ap.parse_args()
    ctx = tenancy.activate_for_script()
    ids = [args.user] if args.user else (tenancy.user_ids() if not ctx.legacy else [None])
    report = {}
    for uid in ids:
        if uid is None:
            report["legacy"] = await run_user(args.limit, args.apply)
            continue
        with tenancy.use_user(uid):
            report[str(uid)] = await run_user(args.limit, args.apply)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
