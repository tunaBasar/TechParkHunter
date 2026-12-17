import sys
import os
import sqlite3
import stat

from app.platform.secrets import SecretStore
from app.platform.settings import all_settings, get_setting, set_setting


def test_secret_roundtrip_and_encrypted(tmp_path, monkeypatch):
    monkeypatch.delenv("TPH_MASTER_KEY", raising=False)
    db = str(tmp_path / "t.db")
    s = SecretStore(db_path=db, key_path=tmp_path / "secret.key")
    s.set("api", "sk-super-secret")
    assert s.get("api") == "sk-super-secret"
    assert s.names() == ["api"]
    raw = sqlite3.connect(db).execute("select value_enc from secrets").fetchone()[0]
    assert b"sk-super-secret" not in bytes(raw)
    if sys.platform != "win32":
        assert stat.S_IMODE(os.stat(tmp_path / "secret.key").st_mode) == 0o600
    # aynı anahtar dosyasıyla yeniden açılır
    assert SecretStore(db_path=db, key_path=tmp_path / "secret.key").get("api") == "sk-super-secret"
    s.delete("api")
    assert s.get("api") is None and s.names() == []


def test_env_master_key_and_wrong_key(tmp_path, monkeypatch):
    db = str(tmp_path / "t.db")
    monkeypatch.setenv("TPH_MASTER_KEY", "parola-bir")
    SecretStore(db_path=db).set("x", "1")
    assert SecretStore(db_path=db).get("x") == "1"
    monkeypatch.setenv("TPH_MASTER_KEY", "parola-iki")
    assert SecretStore(db_path=db).get("x") is None
    assert not (tmp_path / "secret.key").exists()


def test_settings_defaults_and_set(tmp_path):
    db = str(tmp_path / "t.db")
    assert get_setting("cv_retention_days", db_path=db) == 30
    assert get_setting("yok", "d", db_path=db) == "d"
    set_setting("collect_times", ["09:00"], db_path=db)
    assert get_setting("collect_times", db_path=db) == ["09:00"]
    assert all_settings(db)["ai_eval_threshold"] == 40
