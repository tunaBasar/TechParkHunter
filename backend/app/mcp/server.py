"""MCP sunucusunu FastAPI'ye bağlar (streamable HTTP + OAuth uçları).

Uçlar kök dizinde (claude.ai bulma akışı bunları bekler): /mcp, /authorize,
/token, /register, /revoke, /.well-known/oauth-authorization-server,
/.well-known/oauth-protected-resource[/mcp], /mcp-auth/consent.
Yönetim uçları (`/api/mcp/*`) platform girişiyle korunur (routes.py).
"""

from __future__ import annotations

import warnings
from contextlib import AsyncExitStack
from urllib.parse import urlparse

from fastapi import FastAPI
from mcp.server.auth.provider import ProviderTokenVerifier
from mcp.server.auth.routes import build_metadata
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.auth import ProtectedResourceMetadata
from pydantic import AnyHttpUrl
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from app.mcp import oauth, store
from app.mcp.tools import build_server

MCP_PATH = "/mcp"
EXPOSED_PATHS = [
    MCP_PATH, "/authorize", "/token", "/register", "/revoke", oauth.CONSENT_PATH,
    "/.well-known/oauth-authorization-server",
    "/.well-known/oauth-authorization-server/mcp",
    "/.well-known/oauth-protected-resource",
    "/.well-known/oauth-protected-resource/mcp",
]


def public_url() -> str:
    from app.config import settings
    return (getattr(settings, "MCP_PUBLIC_URL", "") or "http://localhost:8000").rstrip("/")


def build_app(base: str | None = None):
    """(starlette_app, provider) döner; her çağrı yeni oturum yöneticisi kurar."""
    base = (base or public_url()).rstrip("/")
    host = urlparse(base).netloc
    provider = oauth.TphProvider(base)
    reg = ClientRegistrationOptions(enabled=True)
    rev = RevocationOptions(enabled=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        auth = AuthSettings(issuer_url=AnyHttpUrl(base), resource_server_url=AnyHttpUrl(base + MCP_PATH),
                            client_registration_options=reg, revocation_options=rev,
                            validate_token_resource=False)
    mcp = build_server(auth=auth, auth_server_provider=provider)
    as_meta = build_metadata(AnyHttpUrl(base), None, reg, rev).model_dump(mode="json", exclude_none=True)
    pr_meta = ProtectedResourceMetadata(
        resource=AnyHttpUrl(base + MCP_PATH), authorization_servers=[AnyHttpUrl(base)],
        resource_name="TechPark Hunter").model_dump(mode="json", exclude_none=True)

    async def as_meta_h(request: Request) -> Response:
        return JSONResponse(as_meta)

    async def pr_meta_h(request: Request) -> Response:
        return JSONResponse(pr_meta)

    for path in ("/.well-known/oauth-authorization-server/mcp",):
        mcp.custom_route(path, ["GET"])(as_meta_h)
    mcp.custom_route("/.well-known/oauth-protected-resource", ["GET"])(pr_meta_h)
    mcp.custom_route(oauth.CONSENT_PATH, ["GET"])(oauth.consent_get)
    mcp.custom_route(oauth.CONSENT_PATH, ["POST"])(oauth.consent_post)

    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[host, f"{host}:*", "localhost:*", "127.0.0.1:*", "testserver"],
        allowed_origins=[base, "http://localhost:*", "http://127.0.0.1:*"])
    app = mcp.streamable_http_app(streamable_http_path=MCP_PATH, stateless_http=True,
                                  transport_security=security)
    return app, mcp, provider


class _Delegate:
    """Kök dizin yollarını, yaşam döngüsünde yeniden kurulan alt uygulamaya iletir."""

    def __init__(self):
        self.app = None

    async def __call__(self, scope, receive, send):
        if self.app is None:
            await JSONResponse({"detail": "MCP sunucusu hazır değil."}, status_code=503)(scope, receive, send)
            return
        from app.platform import auth, tenancy

        ctx = None
        if scope.get("type") == "http" and scope.get("path") == MCP_PATH:
            # Araçlar token sahibinin bağlamında çalışır (doğrulamayı yine MCP katmanı yapar).
            headers = dict(scope.get("headers") or [])
            h = headers.get(b"authorization", b"").decode("latin-1")
            if h.lower().startswith("bearer "):
                r = store.get_token(h[7:].strip(), "access")
                if r and r["user_id"]:
                    ctx = auth.context_for_user(int(r["user_id"]))
        if ctx is None:
            await self.app(scope, receive, send)
            return
        tok = tenancy.set_current(ctx)
        try:
            await self.app(scope, receive, send)
        finally:
            tenancy.reset(tok)


def include(app: FastAPI) -> _Delegate:
    delegate = _Delegate()
    for path in EXPOSED_PATHS:
        app.router.routes.append(Route(path, endpoint=delegate))
    app.state.mcp_delegate = delegate
    app.state.mcp_stack = None
    return delegate


def init_user() -> None:
    store.init_user()


async def startup(app: FastAPI) -> None:
    store.init()
    sub, _mcp, _provider = build_app()
    stack = AsyncExitStack()
    await stack.enter_async_context(sub.router.lifespan_context(sub))
    app.state.mcp_delegate.app = sub
    app.state.mcp_stack = stack


async def shutdown(app: FastAPI) -> None:
    app.state.mcp_delegate.app = None
    stack = getattr(app.state, "mcp_stack", None)
    if stack:
        await stack.aclose()
        app.state.mcp_stack = None
