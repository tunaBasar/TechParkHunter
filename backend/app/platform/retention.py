"""Gönderilmemiş başvurulara ait eski CV PDF'lerini siler."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Callable

from app.platform.db import default_data_dir

# hook(path) -> True ise "bu CV gönderildi", silinmez. Faz 3 paket tablosu kaydeder.
_sent_hooks: list[Callable[[Path], bool]] = []


def register_sent_hook(fn: Callable[[Path], bool]) -> None:
    _sent_hooks.append(fn)


def clear_hooks() -> None:
    _sent_hooks.clear()


def is_sent(path: Path) -> bool:
    return any(h(path) for h in _sent_hooks)


def cleanup_cvs(days: int, base: Path | None = None, now: float | None = None) -> list[str]:
    if base is None:  # ad hoc CV'ler + Faz 3 başvuru paketlerinin CV'leri
        root = default_data_dir() / "applications"
        return [p for sub in ("adhoc", "packets") for p in cleanup_cvs(days, root / sub, now)]
    base = Path(base)
    if not base.exists():
        return []
    cutoff = (now or time.time()) - days * 86400
    removed = []
    for pdf in base.rglob("*.pdf"):
        try:
            if pdf.stat().st_mtime < cutoff and not is_sent(pdf):
                pdf.unlink()
                removed.append(str(pdf))
        except OSError:
            continue
    return removed


async def retention_job() -> None:
    from app.platform.settings import get_setting
    cleanup_cvs(int(get_setting("cv_retention_days", 30)))
