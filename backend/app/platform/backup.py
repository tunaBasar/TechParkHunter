"""Yedekleme: SQLite çevrimiçi yedek + veri dizini tar.gz (browser_profile ve backups hariç).

Sırlar yedeğe girmez: secret.key ve setup_code dosyaları atlanır (veritabanındaki
`secrets` tablosu şifrelidir, anahtarı olmadan okunamaz).
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
import tarfile
from datetime import datetime
from pathlib import Path

from app.platform.db import default_data_dir, default_db_path

log = logging.getLogger(__name__)
EXCLUDE_DIRS = {"browser_profile", "backups"}
EXCLUDE_FILES = {"secret.key", "setup_code", "setup_code.txt"}
KEEP_AUTO = 7


def sqlite_backup(src: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    s = sqlite3.connect(src, timeout=30)
    d = sqlite3.connect(str(dest))
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def make_backup(dest_dir: Path, db_path: str | None = None, data_dir: Path | None = None) -> Path:
    db_path = db_path or default_db_path()
    data_dir = Path(data_dir) if data_dir else default_data_dir()
    dest_dir.mkdir(parents=True, exist_ok=True)
    if Path(db_path).exists():
        sqlite_backup(db_path, dest_dir / "techpark_hunter.db")

    def flt(ti: tarfile.TarInfo):
        parts = Path(ti.name).parts
        if any(p in EXCLUDE_DIRS for p in parts[1:2]) or Path(ti.name).name in EXCLUDE_FILES:
            return None
        return ti

    with tarfile.open(dest_dir / "data.tar.gz", "w:gz") as tf:
        if data_dir.exists():
            tf.add(data_dir, arcname="data", filter=flt)
    return dest_dir


def prune(root: Path, keep: int) -> list[str]:
    if not root.exists():
        return []
    dirs = sorted([p for p in root.iterdir() if p.is_dir()], key=lambda p: p.name)
    gone = []
    for p in dirs[:-keep] if keep > 0 else dirs:
        shutil.rmtree(p, ignore_errors=True)
        gone.append(p.name)
    return gone


def auto_backup(now: datetime | None = None) -> Path:
    now = now or datetime.now()
    root = default_data_dir() / "backups" / "auto"
    out = make_backup(root / now.strftime("%Y-%m-%d_%H%M%S"))
    prune(root, KEEP_AUTO)
    return out


async def backup_job() -> None:
    import asyncio

    out = await asyncio.to_thread(auto_backup)
    log.info("Otomatik yedek alındı: %s", out.name)


if __name__ == "__main__":  # deploy/pull_backup.sh sunucuda bunu çalıştırır
    import sys

    target = Path(sys.argv[1])
    make_backup(target)
    print(target)
