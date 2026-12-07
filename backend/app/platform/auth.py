"""Tek kullanıcılı giriş: argon2 şifre, hash'li Bearer token (30 gün)."""

from __future__ import annotations

import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError, InvalidHashError
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from starlette.responses import JSONResponse

from app.platform.db import connect

TOKEN_DAYS = 30
MIN_PASSWORD_LEN = 8
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_S = 300
# Middleware'in atladığı yollar (önek). WS canlı görünüm kendi token'ını doğrular.
EXEMPT_PREFIXES = ("/api/auth/", "/api/live/")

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


class PasswordBody(BaseModel):
    password: str


router = APIRouter()


@router.get("/status")
async def status():
    return {"initialized": is_initialized()}


@router.post("/setup")
async def setup(body: PasswordBody):
    if is_initialized():
        raise HTTPException(409, "Kurulum zaten yapılmış.")
    if len(body.password) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"Şifre en az {MIN_PASSWORD_LEN} karakter olmalı.")
    with connect() as c:
        c.execute("INSERT INTO auth_user (id, password_hash) VALUES (1, ?)",
                  (_ph.hash(body.password),))
    token, exp = _issue_token()
    return {"token": token, "expires_at": exp}


@router.post("/login")
async def login(body: PasswordBody, request: Request):
    ip = request.client.host if request.client else "?"
    now = time.monotonic()
    q = _fails[ip]
    while q and now - q[0] > LOGIN_WINDOW_S:
        q.popleft()
    if len(q) >= LOGIN_MAX_FAILS:
        raise HTTPException(429, "Çok fazla hatalı deneme. Birkaç dakika sonra tekrar dene.")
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
