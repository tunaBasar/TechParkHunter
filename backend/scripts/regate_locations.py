"""Konum/ikamet/çalışma izni şartını kayıtlı değerlendirmelere geri dönük uygular (yapay zekasız).

    uv run python -m scripts.regate_locations            # kuru çalışma: yalnız sayar
    uv run python -m scripts.regate_locations --apply    # yazar
    uv run python -m scripts.regate_locations --user 2 --apply

Kod kalıpları + kayıtlı yapay zeka `location_requirement` + kayıtlı form sinyalleri kullanılır;
sağlayıcı çağrılmaz. İdempotenttir (sunucu açılışında da aynısı çalışır).
"""

from __future__ import annotations

import argparse
import asyncio
import json

from app.jobs import location_gate as lg
from app.jobs.models import JobStore
from app.platform import tenancy


class _DryStore:
    def __init__(self, store):
        self._s = store

    async def list(self, **kw):
        return await self._s.list(**kw)

    async def update(self, job_id, fields):
        return True


async def run_user(apply: bool) -> dict:
    from app.platform.db import default_db_path

    store = JobStore(default_db_path())
    await store.init()
    return await lg.regate_store(store if apply else _DryStore(store))


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="değişiklikleri yaz (varsayılan: kuru çalışma)")
    ap.add_argument("--user", type=int, help="yalnız bu kullanıcı kimliği")
    args = ap.parse_args()
    ctx = tenancy.activate_for_script()
    ids = [args.user] if args.user else (tenancy.user_ids() if not ctx.legacy else [None])
    report = {}
    for uid in ids:
        if uid is None:
            report["legacy"] = await run_user(args.apply)
            continue
        with tenancy.use_user(uid):
            report[str(uid)] = await run_user(args.apply)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
