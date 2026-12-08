"""Günlüklerde `token=...` sorgu parametresini maskeler (WebSocket URL'leri)."""

from __future__ import annotations

import logging
import re

_RX = re.compile(r"([?&;]token=)[^&\s\"']+", re.I)


def mask(text: str) -> str:
    return _RX.sub(r"\1***", text)


class TokenMaskFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {k: mask(v) if isinstance(v, str) else v for k, v in record.args.items()}
            else:
                record.args = tuple(mask(a) if isinstance(a, str) else a for a in record.args)
        return True


_FILTER = TokenMaskFilter()


def install() -> None:
    """uvicorn günlükleri ve kök işleyicilere filtre ekler (tekrar çağrılabilir)."""
    names = ("uvicorn", "uvicorn.error", "uvicorn.access")
    for n in names:
        lg = logging.getLogger(n)
        if _FILTER not in lg.filters:
            lg.addFilter(_FILTER)
        for h in lg.handlers:
            if _FILTER not in h.filters:
                h.addFilter(_FILTER)
    for h in logging.getLogger().handlers:
        if _FILTER not in h.filters:
            h.addFilter(_FILTER)
