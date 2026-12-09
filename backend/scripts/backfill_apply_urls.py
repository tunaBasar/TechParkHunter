"""Mevcut WWR/RemoteOK/Jobgether ilanlarının gerçek başvuru adresini doldurur (idempotent).

    uv run python -m scripts.backfill_apply_urls                 # kuru çalışma: yalnız raporlar
    uv run python -m scripts.backfill_apply_urls --apply         # yazar
    uv run python -m scripts.backfill_apply_urls --user 2 --limit 40 --delay 1.5

Her kullanıcı kendi veritabanında işlenir. Zaten çözülmüş ilanlara dokunulmaz; çözülemeyenin
eski değeri kalır. Başvurulmuş ilanlar atlanır.
"""

from __future__ import annotations

import argparse
import asyncio
import json

from app.jobs import apply_resolve as ar
from app.jobs.textfix import fix_mojibake
from app.jobs.models import JobStore
from app.platform import tenancy


async def run_user(limit: int, delay: float, apply: bool) -> dict:
    from app.config import settings

    store = JobStore(settings.DATABASE_URL)
    await store.init()
    jobs, _ = await store.list(limit=100000)
    todo = [j for j in jobs if ar.eligible(j) and getattr(j.status, "value", j.status) != "applied"]
    batch = todo[:limit]
    # Bozuk kodlama (mojibake): başlık/şirket/açıklama/konum
    garbled = []
    for j in jobs:
        fixed = {f: fix_mojibake(getattr(j, f) or "") for f in ("title", "company", "description", "location")}
        diff = {f: v for f, v in fixed.items() if v != (getattr(j, f) or "")}
        if diff:
            garbled.append({"job_id": j.id, "fields": sorted(diff)})
            if apply:
                await store.update(j.id, diff)
    cache: dict = {}
    changes, unresolved, rejected = [], 0, []
    for j in batch:
        url, res, rej = None, None, []
        try:
            res = await ar.resolve_detailed(j, delay=delay, cache=cache, rejected=rej)
            url = res["url"] if res else None
        except Exception:  # noqa: BLE001
            pass
        if url and ar.is_resolved(url):
            line = f"{j.company} | {j.title} -> {res.get('board_title') or res['source']} [{res['source']}]"
            changes.append({"job_id": j.id, "check": line, "source": res["source"], "from": j.apply_url, "to": url})
            if apply:
                await store.update(j.id, {"apply_url": url, "apply_url_source": res["source"]})
        else:
            unresolved += 1
        for h in rej:
            rejected.append({"job_id": j.id, "line": f"{j.company} | {j.title}: reddedildi: şirketle eşleşmiyor {h}"})
    return {"candidates": len(todo), "tried": len(batch), "resolved": len(changes),
            "unresolved": unresolved, "rejected": rejected, "applied": apply, "changes": changes,
            "mojibake_fixed": len(garbled), "mojibake": garbled}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="değişiklikleri yaz (varsayılan: kuru çalışma)")
    ap.add_argument("--user", type=int, help="yalnız bu kullanıcı kimliği")
    ap.add_argument("--limit", type=int, default=30, help="kullanıcı başına en çok ilan")
    ap.add_argument("--delay", type=float, default=1.5, help="istekler arası bekleme (sn)")
    args = ap.parse_args()
    ctx = tenancy.activate_for_script()
    ids = [args.user] if args.user else (tenancy.user_ids() if not ctx.legacy else [None])
    report = {}
    for uid in ids:
        if uid is None:
            report["legacy"] = await run_user(args.limit, args.delay, args.apply)
            continue
        with tenancy.use_user(uid):
            report[str(uid)] = await run_user(args.limit, args.delay, args.apply)
    for who, r in report.items():
        for ch in r["changes"]:
            print(f"[{who}] {ch['check']}\n      {ch['from']} -> {ch['to']}")
        for rj in r["rejected"]:
            print(f"[{who}] {rj['line']}")
    print(json.dumps({k: {x: y for x, y in v.items() if x not in ("changes", "rejected")} for k, v in report.items()},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
