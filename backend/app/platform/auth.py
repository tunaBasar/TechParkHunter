"""Tek kullanıcılı giriş: argon2 şifre, hash'li Bearer token (30 gün)."""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import os
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from starlette.responses import JSONResponse

from pathlib import Path

from app.platform.db import connect, default_data_dir

log = logging.getLogger(__name__)

TOKEN_DAYS = 30
MIN_PASSWORD_LEN = 8
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_S = 300
# Middleware'in atladığı yollar (önek). WS canlı görünüm kendi token'ını doğrular.
# /api/live/ muaf DEĞİL: HTTP uçları token ister; WebSocket bu ara katmandan geçmez,
# kendi token kontrolünü (apply/routes.py _ws_authorized) yapar.
EXEMPT_PREFIXES = ("/api/auth/",)

_ph = PasswordHasher()
_fails: dict[str, deque] = defaultdict(deque)

CREATE_SQL = [
    "CREATE TABLE IF NOT EXISTS auth_user (id INTEGER PRIMARY KEY CHECK (id = 1), password_hash TEXT NOT NULL)",
    "CREATE TABLE IF NOT EXISTS auth_tokens (token_hash TEXT PRIMARY KEY, created_at TEXT NOT NULL, expires_at TEXT NOT NULL)",
]


def init() -> None:
    with connect() as c:
        for sql in CREATE_SQL:
            c.execute(sql)


def reset_rate_limit() -> None:
    _fails.clear()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_initialized() -> bool:
    init()
    with connect() as c:
        return c.execute("SELECT 1 FROM auth_user").fetchone() is not None


def _issue_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    exp = now + timedelta(days=TOKEN_DAYS)
    with connect() as c:
        c.execute("DELETE FROM auth_tokens WHERE expires_at < ?", (now.isoformat(),))
        c.execute("INSERT INTO auth_tokens VALUES (?,?,?)",
                  (_hash_token(token), now.isoformat(), exp.isoformat()))
    return token, exp.isoformat()


def verify_token(token: str | None) -> bool:
    if not token:
        return False
    init()
    with connect() as c:
        row = c.execute("SELECT expires_at FROM auth_tokens WHERE token_hash=?",
                        (_hash_token(token),)).fetchone()
    return bool(row and row["expires_at"] > datetime.now(timezone.utc).isoformat())


def bearer_from_request(request: Request) -> str | None:
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return None


def install_auth(app, required=lambda: True) -> None:
    """Tüm /api yollarını korur. `required()` False dönerse kontrol atlanır."""

    @app.middleware("http")
    async def _auth_mw(request: Request, call_next):
        path = request.url.path
        if (request.method == "OPTIONS" or not path.startswith("/api/")
                or path.startswith(EXEMPT_PREFIXES) or not required()):
            return await call_next(request)
        if not verify_token(bearer_from_request(request)):
            return JSONResponse({"detail": "Giriş gerekli."}, status_code=401)
        return await call_next(request)


def _setup_code_path() -> Path:
    return default_data_dir() / "setup_code.txt"


def get_setup_code(create: bool = True) -> str | None:
    """TPH_SETUP_CODE env'i varsa o; yoksa data/setup_code.txt (yoksa üretilir, 0600)."""
    env = (os.environ.get("TPH_SETUP_CODE") or "").strip()
    if env:
        return env
    path = _setup_code_path()
    if path.exists():
        return path.read_text().strip()
    if not create:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    code = secrets.token_urlsafe(9)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(code)
    os.chmod(path, 0o600)
    log.warning("KURULUM KODU (bir kez gösterilir, %s dosyasında da durur): %s", path, code)
    return code


def _trusted(ip: str) -> bool:
    from app.config import settings
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    for item in settings.TRUSTED_PROXIES.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            if addr in ipaddress.ip_network(item, strict=False):
                return True
        except ValueError:
            continue
    return False


def client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "?"
    xff = request.headers.get("x-forwarded-for", "")
    if xff and _trusted(peer):
        first = xff.split(",")[0].strip()
        if first:
            return first
    return peer


def _check_rate(ip: str) -> deque:
    now = time.monotonic()
    q = _fails[ip]
    while q and now - q[0] > LOGIN_WINDOW_S:
        q.popleft()
    if len(q) >= LOGIN_MAX_FAILS:
        raise HTTPException(429, "Çok fazla hatalı deneme. Birkaç dakika sonra tekrar dene.")
    return q


class PasswordBody(BaseModel):
    password: str


class SetupBody(BaseModel):
    password: str
    setup_code: str = ""


router = APIRouter()


@router.get("/status")
async def status():
    init_ = is_initialized()
    if not init_:
        get_setup_code()
    return {"initialized": init_, "setup_code_required": not init_}


@router.post("/setup")
async def setup(body: SetupBody, request: Request):
    if is_initialized():
        raise HTTPException(409, "Kurulum zaten yapılmış.")
    ip = client_ip(request)
    q = _check_rate(ip)
    if not secrets.compare_digest(body.setup_code.strip(), get_setup_code() or ""):
        q.append(time.monotonic())
        raise HTTPException(403, "Kurulum kodu hatalı. Kod sunucudaki data/setup_code.txt dosyasında ya da API günlüğünde.")
    if len(body.password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"Şifre en az {MIN_PASSWORD_LEN} karakter olmalı.")
    with connect() as c:
        c.execute("INSERT INTO auth_user (id, password_hash) VALUES (1, ?)",
                  (_ph.hash(body.password),))
    _setup_code_path().unlink(missing_ok=True)
    token, exp = _issue_token()
    return {"token": token, "expires_at": exp}


@router.post("/login")
async def login(body: PasswordBody, request: Request):
    ip = client_ip(request)
    now = time.monotonic()
    q = _check_rate(ip)
    init()
    with connect() as c:
        row = c.execute("SELECT password_hash FROM auth_user WHERE id=1").fetchone()
    if not row:
        raise HTTPException(400, "Önce ilk kurulumu yap.")
    try:
        _ph.verify(row["password_hash"], body.password)
    except (VerifyMismatchError, InvalidHashError):
        q.append(now)
        raise HTTPException(401, "Şifre hatalı.")
    q.clear()
    token, exp = _issue_token()
    return {"token": token, "expires_at": exp}


@router.post("/logout")
async def logout(request: Request):
    token = bearer_from_request(request)
    if token:
        init()
        with connect() as c:
            c.execute("DELETE FROM auth_tokens WHERE token_hash=?", (_hash_token(token),))
    return {"ok": True}
