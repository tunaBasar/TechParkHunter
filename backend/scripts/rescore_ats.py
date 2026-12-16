"""ATS puanlarını yeni biçimle (base/potential/missing/packet) geri dönük hesaplar. Yapay zeka yok.

    uv run python -m scripts.rescore_ats                   # kuru çalışma: yalnız sayar
    uv run python -m scripts.rescore_ats --apply           # yazar
    uv run python -m scripts.rescore_ats --user 2 --apply --force

İdempotenttir (sunucu açılışında da aynısı çalışır); --force hepsini yeniden hesaplar.
"""

from __future__ import annotations

import argparse
import asyncio
import json

from app.jobs.rescore import rescore_current_user
from app.platform import tenancy


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="değişiklikleri yaz (varsayılan: kuru çalışma)")
    ap.add_argument("--force", action="store_true", help="güncel biçimdekileri de yeniden hesapla")
    ap.add_argument("--user", type=int, help="yalnız bu kullanıcı kimliği")
    args = ap.parse_args()
    ctx = tenancy.activate_for_script()
    ids = [args.user] if args.user else (tenancy.user_ids() if not ctx.legacy else [None])
    report = {}
    for uid in ids:
        if uid is None:
            report["legacy"] = await rescore_current_user(args.force, args.apply)
            continue
        with tenancy.use_user(uid):
            report[str(uid)] = await rescore_current_user(args.force, args.apply)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
