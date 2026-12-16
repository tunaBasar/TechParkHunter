"""JSON değerli ayar deposu (sırsız). Sırlar için secrets.py kullanılır."""

from __future__ import annotations

import json
from typing import Any

from app.platform.db import connect

DEFAULTS: dict[str, Any] = {
    "ai_eval_threshold": 40,
    "outreach_threshold": 70,
    "daily_invite_limit": 10,
    "daily_email_limit": 10,
    "cv_retention_days": 30,
    "collect_times": ["08:30", "13:30", "19:30"],
    "search_schedule": {"enabled": False, "times": ["09:00"]},
    # Teknokent kampanyası süzgeçleri; None: Arama planından türetilir (app/campaign/config.py).
    "campaign_settings": None,
}

# Kaldırılan ayarlar: uca gelirse yok sayılır, GET'te dönmez.
REMOVED = {"auto_packet_daily_limit", "app_variant",
           # 2026-12-16 masaüstü ürün: Easy Apply, toplu otomatik gönderim, telefon ayarları kalktı.
           "easy_apply_enabled", "easy_apply_daily_limit", "easy_apply_min_interval_sec",
           "easy_apply_remaining_today", "batch_auto_submit", "phone_cv_cache", "live_idle_minutes"}

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL
);
"""


def _ensure(c) -> None:
    c.execute(CREATE_SQL)


def get_setting(key: str, default: Any = None, db_path: str | None = None) -> Any:
    with connect(db_path) as c:
        _ensure(c)
        row = c.execute("SELECT value_json FROM app_settings WHERE key=?", (key,)).fetchone()
    if row:
        return json.loads(row["value_json"])
    if default is not None:
        return default
    return DEFAULTS.get(key)


def set_setting(key: str, value: Any, db_path: str | None = None) -> None:
    with connect(db_path) as c:
        _ensure(c)
        c.execute(
            "INSERT INTO app_settings (key, value_json) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
            (key, json.dumps(value, ensure_ascii=False)),
        )


def all_settings(db_path: str | None = None) -> dict[str, Any]:
    with connect(db_path) as c:
        _ensure(c)
        rows = c.execute("SELECT key, value_json FROM app_settings").fetchall()
    out = dict(DEFAULTS)
    out.update({r["key"]: json.loads(r["value_json"]) for r in rows if r["key"] not in REMOVED})
    return out
