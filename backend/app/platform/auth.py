"""Davetli çok kullanıcılı giriş: argon2 şifre, özetiyle saklanan Bearer belirteç (30 gün).

Kullanıcılar, davetler ve belirteçler ortak `shared.db`'de durur. Ara katman
belirteci kullanıcıya çözer ve istek boyunca kullanıcı bağlamını kurar
(bkz. app/platform/tenancy.py); yönlendiriciler yalnızca o kullanıcının
dosyalarını görür.
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
import os
import secrets
import sqlite3
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from starlette.responses import JSONResponse

from app.platform import tenancy
from app.platform.tenancy import shared_connect

log = logging.getLogger(__name__)

TOKEN_DAYS = 30
INVITE_DAYS = 7
MIN_PASSWORD_LEN = 8
LOGIN_MAX_FAILS = 5
LOGIN_WINDOW_S = 300
LAST_SEEN_EVERY_S = 300
DEFAULT_ADMIN_EMAIL = "admin@localhost"
# Middleware'in atladığı yollar (önek). WS canlı görünüm kendi token'ını doğrular.
# /api/live/ muaf DEĞİL: HTTP uçları token ister; WebSocket bu ara katmandan geçmez,
# kendi token kontrolünü (apply/routes.py _ws_authorized) yapar.
EXEMPT_PREFIXES = ("/api/auth/",)
# /api/auth altında yine de giriş gerektirenler (kullanıcı bağlamı kurulur).
AUTHED_AUTH_PATHS = ("/api/auth/me", "/api/auth/password")

_ph = PasswordHasher()
_fails: dict[str, deque] = defaultdict(deque)
_last_seen: dict[int, float] = {}

# Testler: True iken kimliği doğrulanan istek LEGACY bağlamında (eski tek dosya
# yolları) çalışır. Üretimde daima False.
_legacy_requests = False


def set_legacy_requests(on: bool) -> None:
    global _legacy_requests
    _legacy_requests = on


def init() -> None:
    tenancy.init_shared()
    with shared_connect() as c:
        c.execute("CREATE TABLE IF NOT EXISTS auth_tokens (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL,"
                  " created_at TEXT NOT NULL, expires_at TEXT NOT NULL)")
        cols = {r["name"] for r in c.execute("PRAGMA table_info(auth_tokens)")}
        if "user_id" not in cols:  # eski tek kullanıcılı tablo (yalnız test tek dosya modunda)
            c.execute("DROP TABLE auth_tokens")
            c.execute("CREATE TABLE auth_tokens (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL,"
                      " created_at TEXT NOT NULL, expires_at TEXT NOT NULL)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_auth_tokens_user ON auth_tokens(user_id)")


def reset_rate_limit() -> None:
    _fails.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def norm_email(email: str) -> str:
    return (email or "").strip().lower()


def public_user(row) -> dict:
    return {"id": row["id"], "email": row["email"], "name": row["name"],
            "is_admin": bool(row["is_admin"]), "created_at": row["created_at"]}


# --- kullanıcılar -------------------------------------------------------------

def is_initialized() -> bool:
    init()
    with shared_connect() as c:
        return c.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None


def get_user(user_id: int):
    init()
    with shared_connect() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def get_user_by_email(email: str):
    init()
    with shared_connect() as c:
        return c.execute("SELECT * FROM users WHERE email=?", (norm_email(email),)).fetchone()


def first_admin():
    init()
    with shared_connect() as c:
        return c.execute("SELECT * FROM users WHERE is_admin=1 ORDER BY id LIMIT 1").fetchone()


def verify_password(row, password: str) -> bool:
    if not row:
        return False
    try:
        _ph.verify(row["password_hash"], password)
        return True
    except (VerifyMismatchError, InvalidHashError):
        return False


def insert_user(email: str, name: str, password_hash: str, is_admin: bool,
                user_id: int | None = None) -> int:
    """Kullanıcı satırını ekler (dizin/şema kurmaz). E-posta çakışırsa ValueError."""
    init()
    email = norm_email(email)
    try:
        with shared_connect() as c:
            if user_id is None:
                cur = c.execute("INSERT INTO users (email, name, password_hash, is_admin, created_at)"
                                " VALUES (?,?,?,?,?)",
                                (email, name.strip(), password_hash, int(is_admin), _now().isoformat()))
            else:
                cur = c.execute("INSERT INTO users (id, email, name, password_hash, is_admin, created_at)"
                                " VALUES (?,?,?,?,?,?)",
                                (user_id, email, name.strip(), password_hash, int(is_admin), _now().isoformat()))
            return int(cur.lastrowid)
    except sqlite3.IntegrityError:
        raise ValueError("Bu e-posta ile kayıtlı bir hesap zaten var.")


async def create_user(email: str, name: str, password: str, is_admin: bool, *, seed: bool = True) -> int:
    """Kullanıcı + dizin + şema + tohum (ana firma listesi, ortak ilanlar)."""
    uid = insert_user(email, name, _ph.hash(password), is_admin)
    try:
        await provision_user(uid, seed=seed)
    except Exception:
        with shared_connect() as c:
            c.execute("DELETE FROM users WHERE id=?", (uid,))
        tenancy.remove_user_dir(uid)
        raise
    return uid


async def provision_user(uid: int, *, seed: bool = True) -> None:
    if _legacy_requests:
        return
    from app.platform import seed as seed_mod

    with tenancy.use_user(uid):
        await tenancy.init_user_storage()
        if seed:
            await seed_mod.seed_new_user()


def delete_user(uid: int) -> None:
    """Hesabı, belirteçlerini, MCP kayıtlarını ve kullanıcı dizinini siler."""
    init()
    with shared_connect() as c:
        c.execute("DELETE FROM auth_tokens WHERE user_id=?", (uid,))
        c.execute("DELETE FROM users WHERE id=?", (uid,))
    try:
        from app.mcp import store as mcp_store
        mcp_store.delete_user(uid)
    except Exception:  # noqa: BLE001
        log.exception("MCP kayıtları silinemedi (kullanıcı %s)", uid)
    try:
        from app.live.sessions import manager
        manager.close_user_sessions_nowait(uid)
    except Exception:  # noqa: BLE001
        log.exception("Canlı oturumlar kapatılamadı (kullanıcı %s)", uid)
    _last_seen.pop(uid, None)
    tenancy.remove_user_dir(uid)


# --- belirteçler ----------------------------------------------------------------

def _issue_token(user_id: int) -> tuple[str, str]:
    init()
    token = secrets.token_urlsafe(32)
    now = _now()
    exp = now + timedelta(days=TOKEN_DAYS)
    with shared_connect() as c:
        c.execute("DELETE FROM auth_tokens WHERE expires_at < ?", (now.isoformat(),))
        c.execute("INSERT INTO auth_tokens (token_hash, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                  (_hash_token(token), user_id, now.isoformat(), exp.isoformat()))
    return token, exp.isoformat()


def user_for_token(token: str | None):
    """Geçerli belirtecin kullanıcı satırı ya da None."""
    if not token:
        return None
    init()
    with shared_connect() as c:
        return c.execute(
            "SELECT u.* FROM auth_tokens t JOIN users u ON u.id=t.user_id "
            "WHERE t.token_hash=? AND t.expires_at > ?",
            (_hash_token(token), _now().isoformat())).fetchone()


def verify_token(token: str | None) -> bool:
    return user_for_token(token) is not None


def _touch(uid: int) -> None:
    mono = time.monotonic()
    if mono - _last_seen.get(uid, -1e9) < LAST_SEEN_EVERY_S:
        return
    _last_seen[uid] = mono
    with shared_connect() as c:
        c.execute("UPDATE users SET last_seen=? WHERE id=?", (_now().isoformat(), uid))


def context_for_user(uid: int) -> tenancy.UserCtx:
    return tenancy.LEGACY if _legacy_requests else tenancy.UserCtx(int(uid))


def bearer_from_request(request: Request) -> str | None:
    h = request.headers.get("authorization", "")
    if h.lower().startswith("bearer "):
        return h[7:].strip()
    return None


def _fallback_ctx() -> tenancy.UserCtx | None:
    """AUTH_REQUIRED kapalıyken (yalnız yerel geliştirme): ilk yönetici, yoksa LEGACY."""
    if _legacy_requests:
        return tenancy.LEGACY
    admin = first_admin()
    return tenancy.UserCtx(admin["id"]) if admin else tenancy.LEGACY


def install_auth(app, required=lambda: True) -> None:
    """Tüm /api yollarını korur ve kullanıcı bağlamını kurar.
    `required()` False dönerse giriş istenmez (bağlam ilk yöneticinin olur)."""

    @app.middleware("http")
    async def _auth_mw(request: Request, call_next):
        path = request.url.path
        if request.method == "OPTIONS" or not path.startswith("/api/"):
            return await call_next(request)
        exempt = path.startswith(EXEMPT_PREFIXES) and not path.startswith(AUTHED_AUTH_PATHS)
        user = user_for_token(bearer_from_request(request))
        if user is not None:
            ctx = context_for_user(user["id"])
            request.state.user = user
            _touch(user["id"])
        elif exempt:
            return await call_next(request)
        elif not required():
            ctx = _fallback_ctx()
            request.state.user = first_admin()
        else:
            return JSONResponse({"detail": "Giriş gerekli."}, status_code=401)
        tok = tenancy.set_current(ctx)
        try:
            return await call_next(request)
        finally:
            tenancy.reset(tok)


def request_user(request: Request):
    user = getattr(request.state, "user", None)
    if user is None:
        user = user_for_token(bearer_from_request(request))
    if user is None:
        raise HTTPException(401, "Giriş gerekli.")
    return user


def require_admin(request: Request):
    user = request_user(request)
    if not user["is_admin"]:
        raise HTTPException(403, "Bu işlem yalnızca yöneticiye açık.")
    return user


# --- kurulum kodu, IP, hız sınırı -------------------------------------------------

def _setup_code_path() -> Path:
    return tenancy.root_data_dir() / "setup_code.txt"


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


def _check_password_len(pw: str) -> None:
    if len(pw) < MIN_PASSWORD_LEN:
        raise HTTPException(400, f"Şifre en az {MIN_PASSWORD_LEN} karakter olmalı.")


def _check_email(email: str) -> str:
    e = norm_email(email)
    if "@" not in e or len(e) > 254 or " " in e:
        raise HTTPException(400, "Geçerli bir e-posta adresi gir.")
    return e


def _session(uid: int) -> dict:
    token, exp = _issue_token(uid)
    return {"token": token, "expires_at": exp, "user": public_user(get_user(uid))}


# --- uçlar --------------------------------------------------------------------------

class LoginBody(BaseModel):
    password: str
    email: str | None = None


class SetupBody(BaseModel):
    password: str
    setup_code: str = ""
    email: str | None = None
    name: str = ""


class RegisterBody(BaseModel):
    invite_code: str
    email: str
    name: str = ""
    password: str


class PasswordChangeBody(BaseModel):
    current_password: str
    new_password: str


router = APIRouter()


@router.get("/status")
async def status():
    init_ = is_initialized()
    if not init_:
        get_setup_code()
    return {"initialized": init_, "setup_code_required": not init_, "registration": "invite"}


@router.post("/setup")
async def setup(body: SetupBody, request: Request):
    if is_initialized():
        raise HTTPException(409, "Kurulum zaten yapılmış.")
    ip = client_ip(request)
    q = _check_rate(ip)
    if not secrets.compare_digest(body.setup_code.strip(), get_setup_code() or ""):
        q.append(time.monotonic())
        raise HTTPException(403, "Kurulum kodu hatalı. Kod sunucudaki data/setup_code.txt dosyasında ya da API günlüğünde.")
    _check_password_len(body.password)
    email = _check_email(body.email) if body.email else DEFAULT_ADMIN_EMAIL
    try:
        uid = await create_user(email, body.name or "Yönetici", body.password, True)
    except ValueError as e:
        raise HTTPException(409, str(e))
    _setup_code_path().unlink(missing_ok=True)
    return _session(uid)


@router.post("/login")
async def login(body: LoginBody, request: Request):
    ip = client_ip(request)
    now = time.monotonic()
    q = _check_rate(ip)
    if not is_initialized():
        raise HTTPException(400, "Önce ilk kurulumu yap.")
    if body.email:
        row = get_user_by_email(body.email)
        msg = "E-posta ya da şifre hatalı."
    else:
        # Geçiş dönemi (1.0.x uygulamaları): yalnız şifreyle yalnızca ilk yönetici girer.
        row = first_admin()
        msg = "Şifre hatalı."
    if not verify_password(row, body.password):
        q.append(now)
        raise HTTPException(401, msg)
    q.clear()
    return _session(row["id"])


@router.post("/register")
async def register(body: RegisterBody, request: Request):
    ip = client_ip(request)
    q = _check_rate(ip)
    code = body.invite_code.strip()
    now = _now().isoformat()
    init()
    with shared_connect() as c:
        inv = c.execute("SELECT * FROM invites WHERE code=?", (code,)).fetchone()
    if not inv or inv["used_by"] is not None or inv["expires_at"] < now:
        q.append(time.monotonic())
        raise HTTPException(403, "Davet kodu geçersiz, kullanılmış ya da süresi dolmuş.")
    email = _check_email(body.email)
    _check_password_len(body.password)
    if get_user_by_email(email):
        raise HTTPException(409, "Bu e-posta ile kayıtlı bir hesap zaten var.")
    # Daveti önce ayır (yarış: aynı kod iki kez kullanılamaz).
    with shared_connect() as c:
        claimed = c.execute("UPDATE invites SET used_by=0, used_at=? WHERE code=? AND used_by IS NULL",
                            (now, code)).rowcount
    if not claimed:
        raise HTTPException(403, "Davet kodu geçersiz, kullanılmış ya da süresi dolmuş.")
    try:
        uid = await create_user(email, body.name or email.split("@")[0], body.password, False)
    except Exception as e:
        with shared_connect() as c:
            c.execute("UPDATE invites SET used_by=NULL, used_at=NULL WHERE code=?", (code,))
        if isinstance(e, ValueError):
            raise HTTPException(409, str(e))
        raise
    with shared_connect() as c:
        c.execute("UPDATE invites SET used_by=? WHERE code=?", (uid, code))
    q.clear()
    return _session(uid)


@router.get("/me")
async def me(request: Request):
    return public_user(request_user(request))


@router.post("/logout")
async def logout(request: Request):
    token = bearer_from_request(request)
    if token:
        init()
        with shared_connect() as c:
            c.execute("DELETE FROM auth_tokens WHERE token_hash=?", (_hash_token(token),))
    return {"ok": True}


@router.post("/password")
async def change_password(body: PasswordChangeBody, request: Request):
    user = request_user(request)
    q = _check_rate(client_ip(request))
    if not verify_password(user, body.current_password):
        q.append(time.monotonic())
        raise HTTPException(403, "Şifre hatalı.")
    _check_password_len(body.new_password)
    token = bearer_from_request(request) or ""
    with shared_connect() as c:
        c.execute("UPDATE users SET password_hash=? WHERE id=?", (_ph.hash(body.new_password), user["id"]))
        # Diğer cihazlardaki oturumlar kapanır, bu oturum kalır.
        c.execute("DELETE FROM auth_tokens WHERE user_id=? AND token_hash<>?", (user["id"], _hash_token(token)))
    return {"ok": True}


# --- yönetici -------------------------------------------------------------------------

admin_router = APIRouter()


class InviteBody(BaseModel):
    note: str = ""


def _invite_out(r) -> dict:
    return {"code": r["code"], "note": r["note"], "created_at": r["created_at"],
            "expires_at": r["expires_at"], "used_by": r["used_by"] or None}


@admin_router.post("/invites")
async def create_invite(request: Request, body: InviteBody | None = None):
    admin = require_admin(request)
    code = secrets.token_urlsafe(9)
    now = _now()
    with shared_connect() as c:
        c.execute("INSERT INTO invites (code, note, created_by, created_at, expires_at) VALUES (?,?,?,?,?)",
                  (code, (body.note if body else "")[:200], admin["id"], now.isoformat(),
                   (now + timedelta(days=INVITE_DAYS)).isoformat()))
        row = c.execute("SELECT * FROM invites WHERE code=?", (code,)).fetchone()
    return _invite_out(row)


@admin_router.get("/invites")
async def list_invites(request: Request):
    require_admin(request)
    with shared_connect() as c:
        return [_invite_out(r) for r in c.execute("SELECT * FROM invites ORDER BY created_at DESC")]


@admin_router.delete("/invites/{code}")
async def delete_invite(code: str, request: Request):
    require_admin(request)
    with shared_connect() as c:
        n = c.execute("DELETE FROM invites WHERE code=?", (code,)).rowcount
    if not n:
        raise HTTPException(404, "Davet bulunamadı.")
    return {"ok": True}


@admin_router.get("/users")
async def list_users(request: Request):
    require_admin(request)
    with shared_connect() as c:
        rows = c.execute("SELECT * FROM users ORDER BY id").fetchall()
    return [{**public_user(r), "last_seen": r["last_seen"]} for r in rows]


@admin_router.delete("/users/{user_id}")
async def admin_delete_user(user_id: int, request: Request):
    admin = require_admin(request)
    if user_id == admin["id"]:
        raise HTTPException(400, "Yönetici kendi hesabını silemez.")
    if not get_user(user_id):
        raise HTTPException(404, "Kullanıcı bulunamadı.")
    delete_user(user_id)
    return {"ok": True}


# --- hesap ------------------------------------------------------------------------------

account_router = APIRouter()


class AccountDeleteBody(BaseModel):
    password: str


@account_router.delete("/account")
async def delete_account(body: AccountDeleteBody, request: Request):
    user = request_user(request)
    if user["is_admin"]:
        raise HTTPException(400, "Yönetici kendi hesabını silemez.")
    q = _check_rate(client_ip(request))
    if not verify_password(user, body.password):
        q.append(time.monotonic())
        raise HTTPException(403, "Şifre hatalı.")
    delete_user(user["id"])
    return {"ok": True}
