"""OAuth 2.1 yetkilendirme sunucusu sağlayıcısı + onay sayfası.

Çok kullanıcılı: onay sayfası e-posta + şifre ister (platform auth, argon2);
verilen kod ve token'lar o kullanıcıya bağlanır.
Giriş hız sınırı platformun `auth._check_rate` mantığını kullanır.
"""

from __future__ import annotations

import html
import json
import secrets
import time
from urllib.parse import urlparse

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse

from app.mcp import store
from app.platform import auth

CONSENT_PATH = "/mcp-auth/consent"
ALLOWED_REDIRECTS = {
    "https://claude.ai/api/mcp/auth_callback",
    "https://claude.com/api/mcp/auth_callback",
}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]", "::1"}


def redirect_allowed(uri: str) -> bool:
    if uri in ALLOWED_REDIRECTS:
        return True
    p = urlparse(uri)
    # Yerel araçlar (MCP Inspector, Claude Code, testler): yalnızca döngü adresi
    return p.scheme == "http" and (p.hostname or "") in {"localhost", "127.0.0.1", "::1"} and not p.fragment


class TphProvider:
    """OAuthAuthorizationServerProvider uygulaması (SQLite destekli)."""

    def __init__(self, public_url: str):
        self.public_url = public_url.rstrip("/")

    # -- istemciler --
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        d = store.get_client(client_id)
        return OAuthClientInformationFull.model_validate(d) if d else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = [str(u) for u in (client_info.redirect_uris or [])]
        if not uris or not all(redirect_allowed(u) for u in uris):
            raise RegistrationError(
                "invalid_redirect_uri",
                "Yalnızca Claude geri dönüş adresleri (claude.ai) ve yerel adresler kabul edilir.")
        if store.client_count() >= store.MAX_CLIENTS:
            store.purge_unused_clients(older_than=0)
            if store.client_count() >= store.MAX_CLIENTS:
                raise RegistrationError("invalid_client_metadata", "Çok fazla kayıtlı istemci.")
        store.save_client(client_info.client_id or "", client_info.model_dump(mode="json"))

    # -- yetkilendirme --
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        pid = store.save_pending({
            "client_id": client.client_id,
            "client_name": client.client_name or "",
            "redirect_uri": str(params.redirect_uri),
            "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly,
            "state": params.state,
            "scopes": params.scopes or [],
            "code_challenge": params.code_challenge,
            "resource": params.resource,
        })
        return f"{self.public_url}{CONSENT_PATH}?req={pid}"

    async def load_authorization_code(self, client, authorization_code: str):
        d = store.get_code(authorization_code)
        if not d or d["client_id"] != client.client_id or not d.get("user_id"):
            return None
        return AuthorizationCode.model_validate({k: v for k, v in d.items() if k != "user_id"})

    async def exchange_authorization_code(self, client, authorization_code) -> OAuthToken:
        d = store.get_code(authorization_code.code)
        store.drop_code(authorization_code.code)  # tek kullanımlık
        if not d or not d.get("user_id"):
            raise TokenError("invalid_grant", "Yetkilendirme kodu geçersiz.")
        t = store.issue_tokens(client.client_id or "", authorization_code.scopes,
                               authorization_code.resource, int(d["user_id"]))
        return OAuthToken(access_token=t["access_token"], expires_in=t["expires_in"],
                          scope=t["scope"] or None, refresh_token=t["refresh_token"])

    # -- yenileme --
    async def load_refresh_token(self, client, refresh_token: str):
        r = store.get_token(refresh_token, "refresh")
        if not r or r["client_id"] != client.client_id:
            return None
        return RefreshToken(token=refresh_token, client_id=r["client_id"],
                            scopes=r["scopes"].split(), expires_at=r["expires_at"],
                            resource=r["resource"])

    async def exchange_refresh_token(self, client, refresh_token, scopes: list[str]) -> OAuthToken:
        r = store.get_token(refresh_token.token, "refresh")
        if not r:
            raise TokenError("invalid_grant", "Yenileme token'ı geçersiz.")
        granted = scopes or refresh_token.scopes
        if not set(granted) <= set(refresh_token.scopes):
            raise TokenError("invalid_scope", "İstenen kapsam genişletilemez.")
        if not r["user_id"]:
            raise TokenError("invalid_grant", "Yenileme token'ı geçersiz.")
        store.drop_family(r["family"])  # döndürme: eski çift geçersiz
        t = store.issue_tokens(client.client_id or "", granted, r["resource"], int(r["user_id"]))
        return OAuthToken(access_token=t["access_token"], expires_in=t["expires_in"],
                          scope=t["scope"] or None, refresh_token=t["refresh_token"])

    # -- erişim --
    async def load_access_token(self, token: str):
        r = store.get_token(token, "access")
        if not r or not r["user_id"]:
            return None
        return AccessToken(token=token, client_id=r["client_id"], scopes=r["scopes"].split(),
                           expires_at=r["expires_at"], resource=r["resource"])

    async def revoke_token(self, token) -> None:
        for kind in ("access", "refresh"):
            r = store.get_token(token.token, kind)
            if r:
                store.drop_family(r["family"])
                return


# --- onay sayfası ---------------------------------------------------------------

_STYLE = ("body{font-family:system-ui,sans-serif;background:#0f1115;color:#e8eaed;margin:0;"
          "display:flex;min-height:100vh;align-items:center;justify-content:center}"
          ".c{max-width:380px;width:100%;margin:16px;padding:24px;background:#181b22;"
          "border:1px solid #2a2f3a;border-radius:14px}"
          "h1{font-size:19px;margin:0 0 8px}p{font-size:14px;color:#aab0bc;line-height:1.5}"
          "ul{font-size:14px;color:#aab0bc;padding-left:18px}"
          "input{width:100%;box-sizing:border-box;padding:12px;margin:8px 0 14px;border-radius:10px;"
          "border:1px solid #3a4150;background:#0f1115;color:#fff;font-size:16px}"
          "button{width:100%;padding:12px;border-radius:10px;border:0;font-size:15px;font-weight:600;"
          "margin-top:6px;cursor:pointer}.ok{background:#4f8cff;color:#fff}"
          ".no{background:#2a2f3a;color:#e8eaed}.err{color:#ff7b7b;font-size:14px}")


def _page(body: str, status: int = 200) -> HTMLResponse:
    doc = (f"<!doctype html><html lang='tr'><meta charset='utf-8'>"
           f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>TechPark Hunter bağlayıcı izni</title><style>{_STYLE}</style>"
           f"<div class='c'>{body}</div></html>")
    return HTMLResponse(doc, status_code=status, headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        "Referrer-Policy": "no-referrer"})


def _consent_form(pid: str, pending: dict, error: str = "") -> str:
    name = html.escape(pending.get("client_name") or "Adsız istemci")
    host = html.escape(urlparse(pending["redirect_uri"]).netloc)
    err = f"<p class='err'>{html.escape(error)}</p>" if error else ""
    return (
        "<h1>Bağlayıcı izni</h1>"
        f"<p><b>{name}</b> ({host}) TechPark Hunter'a bağlanmak istiyor.</p>"
        "<p>İzin verirsen şunları yapabilir:</p><ul>"
        "<li>İlanları, başvuru geçmişini ve şirketleri okuma</li>"
        "<li>İlan değerlendirme ve başvuru paketi hazırlatma</li>"
        "<li>Arama Profilini okuma ve güncelleme (önceki sürüm yedeklenir)</li>"
        "<li>Hayat Belgesinde arama, ekleme önerisi (onayına düşer)</li>"
        "<li>Onay kuyruğuna taslak ekleme</li></ul>"
        "<p>Mail/mesaj gönderemez, başvuramaz, sırlara erişemez.</p>"
        f"{err}<form method='post'><input type='hidden' name='req' value='{html.escape(pid)}'>"
        "<label>E-posta</label>"
        "<input type='email' name='email' autocomplete='username' autofocus>"
        "<label>Uygulama şifren</label>"
        "<input type='password' name='password' autocomplete='current-password'>"
        "<button class='ok' name='action' value='allow'>İzin ver</button>"
        "<button class='no' name='action' value='deny' formnovalidate>Reddet</button></form>")


def _verify_user(email: str, password: str) -> int | None:
    """E-posta + şifre doğruysa kullanıcı kimliği. E-posta boşsa (eski bağlayıcı
    akışı) yalnızca ilk yönetici şifresiyle kabul edilir."""
    row = auth.get_user_by_email(email) if email.strip() else auth.first_admin()
    return int(row["id"]) if auth.verify_password(row, password) else None


async def consent_get(request: Request) -> HTMLResponse:
    pid = request.query_params.get("req", "")
    pending = store.get_pending(pid)
    if not pending:
        return _page("<h1>İstek süresi doldu</h1><p>Claude'dan bağlantıyı yeniden başlat.</p>", 400)
    if not auth.is_initialized():
        return _page("<h1>Kurulum gerekli</h1><p>Önce TechPark Hunter uygulamasında ilk kurulumu yap.</p>", 400)
    return _page(_consent_form(pid, pending))


async def consent_post(request: Request):
    form = await request.form()
    pid = str(form.get("req", ""))
    pending = store.get_pending(pid)
    if not pending:
        return _page("<h1>İstek süresi doldu</h1><p>Claude'dan bağlantıyı yeniden başlat.</p>", 400)
    redirect = pending["redirect_uri"]
    if str(form.get("action")) == "deny":
        store.drop_pending(pid)
        return RedirectResponse(construct_redirect_uri(
            redirect, error="access_denied", state=pending.get("state")), status_code=303)

    ip = auth.client_ip(request)
    try:
        q = auth._check_rate(ip)
    except Exception:
        return _page(_consent_form(pid, pending, "Çok fazla hatalı deneme. Birkaç dakika sonra tekrar dene."), 429)
    user_id = _verify_user(str(form.get("email", "")), str(form.get("password", "")))
    if user_id is None:
        q.append(time.monotonic())
        return _page(_consent_form(pid, pending, "E-posta ya da şifre hatalı."), 401)
    q.clear()

    store.drop_pending(pid)
    code = secrets.token_urlsafe(32)
    scopes = pending["scopes"]
    store.save_code(code, AuthorizationCode(
        code=code, scopes=scopes, expires_at=time.time() + store.CODE_TTL,
        client_id=pending["client_id"], code_challenge=pending["code_challenge"],
        redirect_uri=redirect,
        redirect_uri_provided_explicitly=pending["redirect_uri_provided_explicitly"],
        resource=pending.get("resource"), subject=f"user:{user_id}").model_dump(mode="json")
        | {"user_id": user_id})
    return RedirectResponse(construct_redirect_uri(redirect, code=code, state=pending.get("state")),
                            status_code=303)
