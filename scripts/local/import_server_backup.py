#!/usr/bin/env python3
"""Sunucu yedeğini (data.tar.gz) yerel TechParkHunter veri dizinine taşır.

Uygulama KAPALIYKEN çalıştır:
  cd backend && uv run python ../scripts/local/import_server_backup.py /yol/data.tar.gz
Önce mevcut yerel veri zaman damgalı yedeklenir. Sırların değerleri yazdırılmaz.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND))


def _running(root: Path) -> str | None:
    rt = root / "server.json"
    if not rt.is_file():
        return None
    try:
        url = json.loads(rt.read_text())["url"]
        with urllib.request.urlopen(f"{url}/health", timeout=2) as r:
            return url if r.status == 200 else None
    except Exception:  # noqa: BLE001
        return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive", type=Path)
    ap.add_argument("--json", action="store_true", help="Özeti JSON yaz")
    args = ap.parse_args()
    args.archive = args.archive.resolve()
    # Başlatıcıyla aynı .env/ayarları kullan, çağıranın çalışma dizininden bağımsız.
    os.chdir(BACKEND)
    os.umask(0o077)
    # Aynı politikayı başlatıcı da uygular: eski .env DATA_DIR=data dikkate alınmaz.
    # OS varsayılanı, yalnız açıkça verilen DATA_DIR ortam değişkeniyle değişir.
    from app.config import default_data_dir, settings
    data_dir = os.environ.get("DATA_DIR") or default_data_dir()
    os.environ["DATA_DIR"] = data_dir
    settings.DATA_DIR = data_dir

    from app.platform.server_import import ImportErrorTPH, import_server_backup, summary_text, to_json
    from app.platform.tenancy import root_data_dir

    root = root_data_dir().resolve()
    url = _running(root)
    if url:
        print(f"Uygulama çalışıyor ({url}). Önce pencereyi kapatıp arka ucu durdur.", file=sys.stderr)
        return 1
    print(f"Yerel veri dizini: {root}")
    try:
        res = import_server_backup(args.archive, root)
    except ImportErrorTPH as exc:
        print(f"HATA: {exc}", file=sys.stderr)
        return 1
    print(to_json(res) if args.json else summary_text(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
