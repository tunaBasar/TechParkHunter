"""Çok kullanıcılı bağlam: her isteğin/işin hangi kullanıcının verisine eriştiği.

Yerleşim (kök = ortam değişkeni DATA_DIR):
    <kök>/shared.db            kullanıcılar, davetler, belirteçler, MCP, ortak dizin
    <kök>/secret.key           sunucu ana anahtarı (TPH_MASTER_KEY yoksa)
    <kök>/users/<id>/tph.db    kullanıcının bütün tabloları
    <kök>/users/<id>/...       profil, Hayat Belgesi, CV envanteri, paketler, outbox,
                               browser_profile, yedekler

`settings.DATA_DIR`, `DATABASE_URL`, `CV_INVENTORY_PATH`, `BROWSER_PROFILE_DIR`,
`CV_PATH` bağlama göre çözülür (bkz. config.Settings.__getattribute__). Bağlam
yoksa `NoUserContext` fırlatılır: kullanıcı verisine sessizce ortak dizinden
erişilmez. Kök yolların tek kaçış kapısı `root_data_dir()`.

LEGACY bağlamı eski tek kullanıcılı yolları (ayarların ham değeri) kullanır;
yalnızca testler ve eski betikler içindir.
"""

from __future__ import annotations

import contextvars
import logging
import shutil
import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)

CONTEXT_FIELDS = frozenset({"DATA_DIR", "DATABASE_URL", "CV_INVENTORY_PATH",
                            "BROWSER_PROFILE_DIR", "CV_PATH"})
USER_DB_NAME = "tph.db"


class NoUserContext(RuntimeError):
    """Kullanıcı bağlamı kurulmadan kullanıcı verisine erişildi."""


@dataclass(frozen=True)
class UserCtx:
    id: int | None  # None yalnız LEGACY
    legacy: bool = False


LEGACY = UserCtx(None, legacy=True)
_current: contextvars.ContextVar[UserCtx | None] = contextvars.ContextVar("tph_user", default=None)


# --- bağlam -------------------------------------------------------------------

def current() -> UserCtx:
    ctx = _current.get()
    if ctx is None:
        raise NoUserContext("Kullanıcı bağlamı yok: kullanıcı verisine bağlamsız erişilemez.")
    return ctx


def current_or_none() -> UserCtx | None:
    return _current.get()


def current_user_id() -> int | None:
    """Bağlamdaki kullanıcı (LEGACY'de 1 sayılır, bağlamsızsa None)."""
    ctx = _current.get()
    if ctx is None:
        return None
    return 1 if ctx.legacy else ctx.id


def set_current(ctx: UserCtx | None) -> contextvars.Token:
    return _current.set(ctx)


def reset(token: contextvars.Token) -> None:
    _current.reset(token)


@contextmanager
def use_user(user_id: int):
    tok = _current.set(UserCtx(int(user_id)))
    try:
        yield
    finally:
        _current.reset(tok)


@contextmanager
def use_legacy():
    tok = _current.set(LEGACY)
    try:
        yield
    finally:
        _current.reset(tok)


@contextmanager
def no_user():
    tok = _current.set(None)
    try:
        yield
    finally:
        _current.reset(tok)


# --- yollar -------------------------------------------------------------------

def _raw(name: str) -> Any:
    from app.config import settings

    return object.__getattribute__(settings, "__dict__")[name]


def root_data_dir() -> Path:
    """Ham DATA_DIR (kök). Kullanıcıdan bağımsız ortak dosyalar içindir."""
    return Path(_raw("DATA_DIR"))


_shared_override: str | None = None


def set_shared_db_path(path: str | None) -> None:
    global _shared_override
    _shared_override = path


def shared_db_path() -> str:
    if _shared_override:
        return _shared_override
    ctx = _current.get()
    if ctx is not None and ctx.legacy:
        from app.platform import db

        if db._override:  # testlerin tek dosya modu: eski davranış (her şey aynı dosyada)
            return db._override
    return str(root_data_dir() / "shared.db")


def users_root() -> Path:
    return root_data_dir() / "users"


def user_dir(user_id: int) -> Path:
    return users_root() / str(int(user_id))


def user_db_path(user_id: int) -> str:
    return str(user_dir(user_id) / USER_DB_NAME)


def resolve_setting(name: str, raw: Any) -> Any:
    """config.Settings bu alanları buradan geçirir."""
    ctx = current()
    if ctx.legacy:
        return raw
    d = user_dir(ctx.id)
    if name == "DATA_DIR":
        return str(d)
    if name == "DATABASE_URL":
        return str(d / USER_DB_NAME)
    if name == "CV_INVENTORY_PATH":
        return str(d / "profile" / "cv_inventory.yaml")
    if name == "BROWSER_PROFILE_DIR":
        return str(d / "browser_profile")
    if name == "CV_PATH":
        return str(d / "profile" / "cv.pdf")
    return raw


# --- ortak veritabanı ----------------------------------------------------------

SHARED_SQL = [
    """CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        email TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL DEFAULT '',
        password_hash TEXT NOT NULL,
        is_admin INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        last_seen TEXT)""",
    """CREATE TABLE IF NOT EXISTS invites (
        code TEXT PRIMARY KEY,
        note TEXT NOT NULL DEFAULT '',
        created_by INTEGER,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        used_by INTEGER,
        used_at TEXT)""",
    """CREATE TABLE IF NOT EXISTS user_tokens (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS idx_user_tokens_user ON user_tokens(user_id)",
    # Ortak ilan dizini: herkese açık kaynaklardan toplanan ham ilanlar.
    """CREATE TABLE IF NOT EXISTS shared_jobs (
        id TEXT PRIMARY KEY, source TEXT NOT NULL, data TEXT NOT NULL,
        collected_at TEXT NOT NULL)""",
    # Herkese açık kaynak yanıt önbelleği (aynı URL kullanıcı sayısınca çekilmez).
    """CREATE TABLE IF NOT EXISTS shared_fetch (
        url TEXT PRIMARY KEY, body BLOB NOT NULL, fetched_at REAL NOT NULL)""",
]


@contextmanager
def shared_connect():
    from app.platform.db import open_conn
    conn = open_conn(shared_db_path())
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_shared() -> None:
    Path(shared_db_path()).parent.mkdir(parents=True, exist_ok=True)
    with shared_connect() as c:
        for sql in SHARED_SQL:
            c.execute(sql)
    # Ana firma listesi: kullanıcı DB'siyle aynı `companies` şeması.
    from app.storage.db import CREATE_INDEXES_SQL, CREATE_TABLE_SQL

    with shared_connect() as c:
        c.execute(CREATE_TABLE_SQL)
        for sql in CREATE_INDEXES_SQL:
            c.execute(sql)


def user_ids() -> list[int]:
    init_shared()
    with shared_connect() as c:
        return [r["id"] for r in c.execute("SELECT id FROM users ORDER BY id")]


def legacy_layout_pending() -> str | None:
    """Taşınmamış eski kurulum varsa açıklama döner (uygulama başlamayı reddeder)."""
    root = root_data_dir()
    legacy_db = Path(_raw("DATABASE_URL"))
    has_users = (root / "shared.db").exists() and bool(user_ids())
    if has_users:
        return None
    if legacy_db.exists() and legacy_db.stat().st_size > 0:
        return (f"Eski tek kullanıcılı kurulum bulundu ({legacy_db}) ama çok kullanıcılı yapıya "
                "taşınmamış. Uygulamayı durdurup taşıma betiğini çalıştır:\n"
                "  docker compose -f deploy/docker-compose.yml run --rm api "
                "uv run --no-sync python -m scripts.migrate_to_multiuser --email SENIN@EPOSTA --name 'Adın' --apply\n"
                "(yerelde: cd backend && uv run python -m scripts.migrate_to_multiuser ... --apply)")
    return None


# --- kullanıcı tabloları ve dolaşma --------------------------------------------

_user_initializers: list[Callable[[], Any]] = []


def register_user_initializer(fn: Callable[[], Any]) -> None:
    """Kullanıcı DB'sinin şemasını kuran fonksiyon (senkron ya da async)."""
    key = getattr(fn, "__qualname__", repr(fn))
    _user_initializers[:] = [f for f in _user_initializers if getattr(f, "__qualname__", repr(f)) != key]
    _user_initializers.append(fn)


async def init_user_storage() -> None:
    """Bağlamdaki kullanıcının dizinini ve tablolarını kurar (idempotent)."""
    import inspect

    from app.config import settings

    Path(settings.DATA_DIR).mkdir(parents=True, exist_ok=True)
    for fn in list(_user_initializers):
        res = fn()
        if inspect.isawaitable(res):
            await res


async def for_each_user(fn: Callable[[], Awaitable[Any]], *, label: str = "") -> dict[int, Any]:
    """Her kullanıcı için bağlam kurup `fn()`'i çalıştırır. Bir kullanıcının
    hatası diğerlerini durdurmaz; sonuç {user_id: değer | Exception}."""
    out: dict[int, Any] = {}
    for uid in user_ids():
        with use_user(uid):
            try:
                out[uid] = await fn()
            except Exception as exc:  # noqa: BLE001
                log.exception("Kullanıcı %s için iş hata verdi: %s", uid, label or getattr(fn, "__name__", "?"))
                out[uid] = exc
    return out


def remove_user_dir(user_id: int) -> None:
    d = user_dir(user_id)
    if d.exists():
        shutil.rmtree(d)


def activate_for_script() -> UserCtx:
    """Komut satırı betikleri (scripts/): taşınmış kurulumda TPH_USER_ID (varsayılan 1)
    kullanıcısının bağlamı, taşınmamış eski kurulumda LEGACY. Hiçbir şey yazmaz."""
    import os

    ctx = _current.get()
    if ctx is not None:
        return ctx
    shared = root_data_dir() / "shared.db"
    ctx = LEGACY
    if shared.exists():
        conn = sqlite3.connect(f"file:{shared}?mode=ro", uri=True)
        try:
            has = conn.execute("SELECT 1 FROM sqlite_master WHERE name='users'").fetchone() and \
                conn.execute("SELECT 1 FROM users LIMIT 1").fetchone()
        finally:
            conn.close()
        if has:
            ctx = UserCtx(int(os.environ.get("TPH_USER_ID", "1")))
    _current.set(ctx)
    return ctx
