"""Mojibake onarımı: UTF-8 metin yanlışlıkla Latin-1/cp1252 olarak çözülmüşse geri çevirir.

Yalnız tipik işaretler (â\x80\x93, â€“, Ã¼, Â ...) varsa denenir ve onarım sonucu işaret
azalmışsa kabul edilir; temiz metne dokunulmaz.
"""

from __future__ import annotations

import re

_MARK = re.compile("[ÃÂÄÅ][\x80-\xbf°±¼§‡ƒ]|â[\x80-\x9f]|â€|ðŸ")


def _score(t: str) -> int:
    return len(_MARK.findall(t))


def fix_mojibake(text: str) -> str:
    if not text or _score(text) == 0:
        return text
    best = text
    for _ in range(2):  # çift kodlama için en çok iki tur
        cur = best
        for enc in ("latin-1", "cp1252"):
            try:
                cand = cur.encode(enc).decode("utf-8")
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
            if _score(cand) < _score(cur):
                best = cand
                break
        if best == cur or _score(best) == 0:
            break
    return best
