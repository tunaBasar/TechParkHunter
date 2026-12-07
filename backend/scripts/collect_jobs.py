"""İlanları toplayıp ATS puanıyla kaydeder (zamanlayıcı/cron için).

    uv run python -m scripts.collect_jobs                 # açık kaynakların hepsi
    uv run python -m scripts.collect_jobs --sources remoteok
"""

import argparse
import asyncio
import json

from app.config import settings
from app.jobs.models import JobStore
from app.jobs.service import collect_and_score


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="*")
    args = ap.parse_args()
    store = JobStore(settings.DATABASE_URL)
    await store.init()
    report = await collect_and_score(settings.DATA_DIR, settings.CV_INVENTORY_PATH, store, args.sources)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
