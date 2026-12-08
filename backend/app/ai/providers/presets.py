"""Önerilen görev -> model + düşünme dağılımı. Veri `recommendations.json` dosyasındadır.

Kod değişmeden güncellenir: tarih (`checked_at`), kaynak adresleri, sağlayıcı notları, görev
başına model, düşünme seviyesi ve gerekçe o dosyadadır. Bu modül yalnızca okur ve doğrular.
Öneri dayatma değildir: arayüz gösterir, kullanıcı tek dokunuşla uygular ya da görev bazında
değiştirir. Kalite görevleri (cv, cover_letter) en güçlü modeli ve yüksek düşünmeyi, orta
görevler dengeli modeli, hacim görevi (alerts) en hafif modeli ve kapalı düşünmeyi alır.
Gemini istisnadır: ücretsiz katmanda hydrogen'in günlük sınırı düşük olduğundan yalnız cv,
cover_letter ve enrich hydrogen kullanır, çok sayıda yapılan işler flash-lite'tadır.

Model ve düşünme eşlemelerinin kaynakları: `thinking.py` başlığı ve JSON içindeki `sources`.
"""

from __future__ import annotations

import copy
import json
from functools import lru_cache
from pathlib import Path

from app.ai.providers.base import TASKS
from app.ai.providers.thinking import LEVELS

CATALOG_PATH = Path(__file__).with_name("recommendations.json")


@lru_cache(maxsize=1)
def _load() -> dict:
    data = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    for p in data["providers"]:
        missing = set(TASKS) - set(p["tasks"])
        if missing:
            raise ValueError(f"{p['type']}/{p['mode']} önerisinde eksik görev: {sorted(missing)}")
    return data


def reload_catalog() -> None:
    _load.cache_clear()


def catalog() -> dict:
    """GET /api/ai/recommendations gövdesi (kopya)."""
    data = _load()
    return {"checked_at": data["checked_at"], "thinking_levels": list(data.get("thinking_levels", LEVELS)),
            "providers": copy.deepcopy(data["providers"])}


def recommendation(type: str, mode: str, task: str) -> dict | None:
    for p in _load()["providers"]:
        if p["type"] == type and p["mode"] == mode:
            return p["tasks"].get(task)
    return None


def preset_model(type: str, mode: str, task: str) -> str | None:
    rec = recommendation(type, mode, task)
    return rec["model"] if rec else None


def preset_thinking(type: str, mode: str, task: str) -> str | None:
    rec = recommendation(type, mode, task)
    return rec.get("thinking") if rec else None
