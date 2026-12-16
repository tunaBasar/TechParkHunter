"""MCP bağlayıcısı: OAuth 2.1 akışı (SDK istemcisiyle), araçlar ve güvenlik sınırları.

Her test geçici veritabanı kullanır; gerçek veriye yazılmaz. Parola/kişi sahtedir.
"""

from __future__ import annotations

import ast
import asyncio
import json
import re
import sqlite3
import sys
import types
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx2
import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI
from mcp import Client
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import AuthorizationCodeResult, OAuthClientInformationFull, OAuthClientMetadata, OAuthToken

from app.jobs.models import JobPosting, JobStore
from app.mcp import server as mcp_server
from app.mcp import store as mcp_store
from app.mcp import tools as mcp_tools
from app.platform import auth
from app.platform import db as platform_db
from app.storage.db import DatabaseManager

BASE = "http://localhost"
PASSWORD = "deneme-parolasi-1"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"


@pytest.fixture
def env(tmp_path, monkeypatch):
    dbp = str(tmp_path / "t.db")
    platform_db.set_db_path(dbp)
    from app.config import settings as cfg
    monkeypatch.setattr(cfg, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cfg, "MCP_PUBLIC_URL", BASE)
    monkeypatch.setattr(mcp_tools, "get_job_store", lambda: job_store)
    db = DatabaseManager(db_path=dbp)
    monkeypatch.setattr(mcp_tools, "get_db", lambda: db)
    job_store = JobStore(dbp)
    auth.reset_rate_limit()
    auth.init()
    auth.insert_user("tuna@example.com", "Tuna", PasswordHasher().hash(PASSWORD), True, user_id=1)
    from app.ai import search_profile
    from app.knowledge import store as kstore
    search_profile.init()
    kstore.init()
    asyncio.run(db.init_db())
    asyncio.run(job_store.init())
    asyncio.run(job_store.upsert([JobPosting(
        id="j1", external_id="e1", source="test", title="Backend Developer", company="Örnek A.Ş.",
        url="https://example.com/j1", description="Python FastAPI ilanı", location="Ankara")]))

    app = FastAPI()
    auth.install_auth(app)
    app.include_router(auth.router, prefix="/api/auth")
    from app.mcp import routes
    app.include_router(routes.router, prefix="/api/mcp")
    mcp_server.include(app)
    yield types.SimpleNamespace(app=app, db=dbp, job_store=job_store)
    platform_db.set_db_path(None)


class Mem:
    def __init__(self):
        self.tokens = None
        self.info = None

    async def get_tokens(self):
        return self.tokens

    async def set_tokens(self, t: OAuthToken):
        self.tokens = t

    async def get_client_info(self):
        return self.info

    async def set_client_info(self, i: OAuthClientInformationFull):
        self.info = i


async def authorize_via_browser(app, url: str, password: str = PASSWORD, action: str = "allow"):
    """Tarayıcı adımı: yetkilendirme → onay sayfası → şifre → geri dönüş adresi."""
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=BASE) as b:
        r = await b.get(url)
        assert r.status_code == 302, r.text
        consent = r.headers["location"]
        page = await b.get(consent)
        assert page.status_code == 200 and "İzin ver" in page.text
        req = parse_qs(urlparse(consent).query)["req"][0]
        r = await b.post(urlparse(consent).path, data={"req": req, "password": password, "action": action})
        return r


async def run_flow(env, fn):
    """Uygulamayı çalıştırır, SDK OAuth istemcisiyle bağlanır, fn(client, storage, hc) çağırır."""
    app = env.app
    await mcp_server.startup(app)
    storage = Mem()
    result = {}

    async def redirect(url: str):
        r = await authorize_via_browser(app, url)
        q = parse_qs(urlparse(r.headers["location"]).query)
        result["cb"] = AuthorizationCodeResult(code=q["code"][0], state=q.get("state", [None])[0])

    async def callback():
        return result["cb"]

    provider = OAuthClientProvider(
        server_url=f"{BASE}/mcp",
        client_metadata=OAuthClientMetadata(client_name="Claude (test)", redirect_uris=[CALLBACK],
                                            grant_types=["authorization_code", "refresh_token"],
                                            response_types=["code"]),
        storage=storage, redirect_handler=redirect, callback_handler=callback)
    hc = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=BASE, auth=provider)
    try:
        async with Client(streamable_http_client(f"{BASE}/mcp", http_client=hc)) as client:
            return await fn(client, storage, hc)
    finally:
        await hc.aclose()
        await mcp_server.shutdown(app)


def call(env, name, args=None, fn=None):
    async def go(client, storage, hc):
        res = await client.call_tool(name, args or {})
        if res.structured_content is not None:
            return res.structured_content
        assert not res.is_error, res.content
        return json.loads(res.content[0].text)
    return asyncio.run(run_flow(env, go))


def test_discovery_metadata_and_401(env):
    async def go():
        await mcp_server.startup(env.app)
        try:
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=env.app), base_url=BASE) as c:
                r = await c.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
                assert r.status_code == 401
                assert "resource_metadata" in r.headers["www-authenticate"]
                prm = (await c.get("/.well-known/oauth-protected-resource/mcp")).json()
                assert prm["resource"] == f"{BASE}/mcp" and prm["authorization_servers"]
                assert (await c.get("/.well-known/oauth-protected-resource")).json()["resource"] == f"{BASE}/mcp"
                for p in ("/.well-known/oauth-authorization-server", "/.well-known/oauth-authorization-server/mcp"):
                    m = (await c.get(p)).json()
                    assert m["code_challenge_methods_supported"] == ["S256"]
                    assert m["registration_endpoint"].endswith("/register")
                    assert m["authorization_endpoint"].endswith("/authorize")
                bad = await c.post("/register", json={"redirect_uris": ["https://evil.example/cb"],
                                                      "client_name": "x"})
                assert bad.status_code == 400
                ok = await c.post("/register", json={"redirect_uris": [CALLBACK], "client_name": "Claude",
                                                     "grant_types": ["authorization_code", "refresh_token"],
                                                     "response_types": ["code"]})
                assert ok.status_code == 201 and ok.json()["client_id"]
        finally:
            await mcp_server.shutdown(env.app)
    asyncio.run(go())


def test_oauth_flow_tools_and_revoke(env):
    names = {}

    async def go(client, storage, hc):
        names["tools"] = {t.name for t in (await client.list_tools()).tools}
        # bağlı istemci listesinde görünür
        api = httpx2.AsyncClient(transport=httpx2.ASGITransport(app=env.app), base_url=BASE)
        r = await api.get("/api/mcp/clients")
        assert r.status_code == 401  # platform girişi gerekir
        with platform_db.connect() as c:
            c.execute("INSERT INTO auth_tokens VALUES ('x',1,'2000-01-01','2999-01-01')")
        tok = auth._issue_token(1)[0]
        h = {"Authorization": f"Bearer {tok}"}
        lst = (await api.get("/api/mcp/clients", headers=h)).json()
        assert len(lst) == 1 and lst[0]["name"] == "Claude (test)"
        assert "secret" not in str(lst).lower() and "token" not in str(lst).lower()
        info = (await api.get("/api/mcp/info", headers=h)).json()
        assert info["url"] == f"{BASE}/mcp" and set(info["tools"]) == set(mcp_tools.ALLOWED_TOOLS)

        # erişim token'ı süresi dolunca SDK yenileme token'ıyla sessizce yeniler
        old = storage.tokens.access_token
        with platform_db.connect() as c:
            c.execute("UPDATE mcp_tokens SET expires_at=1 WHERE kind='access'")
        res = await client.call_tool("application_stats", {})
        assert not res.is_error
        assert storage.tokens.access_token != old

        # iptal: sonraki istek reddedilir
        cid = lst[0]["client_id"]
        assert (await api.delete(f"/api/mcp/clients/{cid}", headers=h)).status_code == 200
        assert (await api.get("/api/mcp/clients", headers=h)).json() == []
        r = await api.post("/mcp", json={"jsonrpc": "2.0", "id": 9, "method": "tools/list"},
                           headers={"Authorization": f"Bearer {storage.tokens.access_token}"})
        await api.aclose()
        return r.status_code

    status = asyncio.run(run_flow(env, go))
    assert names["tools"] == set(mcp_tools.ALLOWED_TOOLS)
    assert status in (401, 403)


def _consent_req(env_app):
    async def go(password, action="allow", attempts=1):
        await mcp_server.startup(env_app)
        try:
            async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=env_app), base_url=BASE) as c:
                reg = (await c.post("/register", json={"redirect_uris": [CALLBACK], "client_name": "C",
                                                       "grant_types": ["authorization_code"],
                                                       "response_types": ["code"]})).json()
                out = []
                for _ in range(attempts):
                    r = await c.get("/authorize", params={
                        "client_id": reg["client_id"], "redirect_uri": CALLBACK, "response_type": "code",
                        "code_challenge": "x" * 43, "code_challenge_method": "S256", "state": "st"})
                    consent = r.headers["location"]
                    req = parse_qs(urlparse(consent).query)["req"][0]
                    r = await c.post("/mcp-auth/consent", data={"req": req, "password": password, "action": action})
                    out.append(r)
                return out
        finally:
            await mcp_server.shutdown(env_app)
    return go


def test_wrong_password_rate_limited_and_deny(env):
    go = _consent_req(env.app)
    rs = asyncio.run(go("yanlis", attempts=6))
    assert [r.status_code for r in rs[:5]] == [401] * 5
    assert rs[5].status_code == 429
    auth.reset_rate_limit()
    r = asyncio.run(go("", action="deny"))[0]
    assert r.status_code == 303 and "error=access_denied" in r.headers["location"] and "state=st" in r.headers["location"]
    r = asyncio.run(go(PASSWORD))[0]
    assert r.status_code == 303 and "code=" in r.headers["location"]


def test_tokens_stored_hashed(env):
    asyncio.run(run_flow(env, lambda c, s, h: asyncio.sleep(0)))

    async def noop(client, storage, hc):
        return storage.tokens.access_token, storage.tokens.refresh_token
    acc, ref = asyncio.run(run_flow(env, noop))
    raw = sqlite3.connect(env.db).execute("select group_concat(token_hash) from mcp_tokens").fetchone()[0] or ""
    assert acc not in raw and ref not in raw


# --- Araçlar ---------------------------------------------------------------

def test_read_tools_and_no_secret_leak(env):
    jobs = call(env, "search_jobs", {"query": "Backend"})
    assert jobs["toplam"] == 1 and jobs["ilanlar"][0]["id"] == "j1"
    assert call(env, "get_job", {"job_id": "j1"})["ilan"]["title"] == "Backend Developer"
    assert call(env, "get_job", {"job_id": "yok"})["ok"] is False
    stats = call(env, "application_stats")
    assert stats["ilan_toplam"] == 1
    assert call(env, "search_companies", {"query": "x"})["toplam"] == 0
    assert call(env, "list_applications")["toplam"] == 0


def test_profile_update_backs_up(env):
    from app.ai.search_profile import get_profile, set_profile
    set_profile("ESKİ PROFİL")
    r = call(env, "update_search_profile", {"text": "YENİ PROFİL"})
    assert r["ok"] and r["onceki_surum_yedeklendi"]
    assert get_profile()["text"] == "YENİ PROFİL"
    with platform_db.connect() as c:
        assert [x["text"] for x in c.execute("select text from mcp_profile_backups")] == ["ESKİ PROFİL"]
    assert call(env, "get_search_profile")["text"] == "YENİ PROFİL"
    assert call(env, "update_search_profile", {"text": "  "})["ok"] is False


def test_life_document_search_and_suggestion_only(env):
    from app.knowledge import store as k
    k.add_document("cv.md", b"# Deniz Ornek\nPython ve FastAPI ile backend gelistirdi.")
    hits = call(env, "search_life_document", {"query": "FastAPI backend"})
    assert hits["sonuclar"]
    docs_before = k.corpus()
    r = call(env, "suggest_life_document_addition", {"text": "Rust ogrendi", "source_url": "https://example.com"})
    assert r["ok"] and r["durum"] == "pending"
    assert k.corpus() == docs_before  # doğrudan eklenmez
    assert [s["status"] for s in k.list_suggestions()] == ["pending"]


def test_queue_tools_draft_only(env):
    from app.outreach import store as oq
    r = call(env, "add_queue_draft", {"type": "email", "body": "Merhaba", "subject": "Başvuru",
                                      "to_addr": "ik@ornek.com", "company": "Örnek"})
    assert r["ok"] and r["durum"] == "draft"
    assert [i["status"] for i in oq.list_items()] == ["draft"]
    listed = call(env, "list_approval_queue", {})
    assert len(listed["taslaklar"]) == 1 and listed["taslaklar"][0]["status"] == "draft"
    # aynı adres ikinci kez açılmaz
    assert call(env, "add_queue_draft", {"type": "email", "body": "x", "subject": "s",
                                         "to_addr": "ik@ornek.com", "company": "Başka"})["ok"] is False
    assert call(env, "add_queue_draft", {"type": "linkedin_invite", "body": "a" * 301,
                                         "profile_url": "https://linkedin.com/in/x"})["ok"] is False
    assert [i["status"] for i in oq.list_items()] == ["draft"]


def test_packet_tools_not_ready_or_delegated(env, monkeypatch):
    monkeypatch.setitem(sys.modules, "app.apply.packets", None)  # içe aktarma ImportError verir
    import app.apply as _apply_pkg
    monkeypatch.delattr(_apply_pkg, "packets", raising=False)  # gerçek modül yüklenmişse
    assert call(env, "get_application_packet", {"job_id": "j1"})["durum"] == "hazır_değil"
    assert call(env, "create_application_packet", {"job_id": "j1"})["durum"] == "hazır_değil"
    fake = types.ModuleType("app.apply.packets")

    async def start_packet(job_id):
        return {"id": "p1", "job_id": job_id, "status": "generating", "cv_path": "",
                "cover_letter": "", "api_key": "SIR"}

    async def ensure_packet(job_id):  # beklemeli sürüm MCP'de kullanılmamalı
        raise AssertionError("MCP üretimi beklememeli")
    fake.start_packet = start_packet
    fake.ensure_packet = ensure_packet
    fake.get_packet_for_job = lambda job_id: None
    monkeypatch.setitem(sys.modules, "app.apply.packets", fake)
    import app.apply
    monkeypatch.setattr(app.apply, "packets", fake, raising=False)
    r = call(env, "create_application_packet", {"job_id": "j1"})
    assert r["packet_id"] == "p1" and r["status"] == "generating"
    assert r["paket"]["cv_hazir"] is False and "cv_path" not in r["paket"] and "api_key" not in r["paket"]
    assert call(env, "get_application_packet", {"job_id": "j1"})["paket"] is None
    fake.get_packet_for_job = lambda job_id: {"id": "p1", "job_id": job_id, "status": "ready",
                                              "cv_path": "/srv/x.pdf", "cover_letter": "Merhaba"}
    g = call(env, "get_application_packet", {"job_id": "j1"})
    assert g["paket"]["status"] == "ready" and g["paket"]["cv_hazir"] is True


def test_evaluate_without_provider_is_graceful(env):
    r = call(env, "evaluate_job", {"job_id": "j1"})
    assert r["ok"] is False and r["mesaj"]


# --- Güvenlik sınırları ----------------------------------------------------------

def test_tool_allowlist_exact_and_no_forbidden_names():
    srv = mcp_tools.build_server()
    names = {t.name for t in asyncio.run(srv.list_tools())}
    assert names == set(mcp_tools.ALLOWED_TOOLS)
    for n in names:
        assert not re.search(r"approve|send|submit|apply_to|fill|mark_applied|secret|provider|setting|limit", n), n


MCP_DIR = Path(mcp_tools.__file__).parent
FORBIDDEN = [
    r"platform\.secrets", r"get_secret_store", r"platform\.settings", r"set_setting", r"get_setting",
    r"ai\.providers", r"\btransition\b", r"outreach\.(sender|inbox|send)", r"/queue/approve",
    r"api/queue", r"/applied", r"/fill\b", r"email\.service", r"EmailService", r"smtplib",
    r"automation\.browser", r"browser_session", r"app\.live", r"packets\.(fill|mark|applied)",
    r"insert_records", r"send_push", r"daily_(invite|email)_limit",
]


def _code_only(src: str) -> str:
    """Yorum ve docstring'leri atar; yalnızca çalışan kodu ve dize sabitlerini bırakır."""
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            b = node.body
            if b and isinstance(b[0], ast.Expr) and isinstance(getattr(b[0], "value", None), ast.Constant) \
                    and isinstance(b[0].value.value, str):
                b[0].value.value = ""
    return ast.unparse(tree)


def test_no_code_path_to_forbidden_endpoints():
    # oauth/server/store/routes dahil tüm paket; yalnızca tools.py'deki izinli içe aktarmalar hariç
    for f in MCP_DIR.glob("*.py"):
        src = _code_only(f.read_text(encoding="utf-8"))
        for pat in FORBIDDEN:
            # ai.providers yalnızca hata sınıfları için evaluate aracında içe aktarılır
            if pat == r"ai\.providers" and f.name == "tools.py":
                assert set(re.findall(r"from app\.ai\.providers\.(\w+) import (.+)", src)) == {
                    ("base", "ProviderError, ProviderNotConfigured")}
                continue
            assert not re.search(pat, src), f"{f.name}: yasaklı desen {pat}"
    src = _code_only((MCP_DIR / "tools.py").read_text(encoding="utf-8"))
    assert re.findall(r"from app\.outreach import (\w+ as \w+)", src) == ["store as oq"] * 2
    for fn in re.findall(r"\boq\.(\w+)", src):
        assert fn in {"PENDING", "list_items", "duplicate_exists", "create_item"}, fn


def test_scrub_removes_secret_like_keys():
    d = {"a": 1, "api_key": "x", "n": {"password": "p", "ok": [{"Authorization": "b", "v": 2}]},
         "refresh_token": "t", "cookie": "c"}
    assert mcp_tools.scrub(d) == {"a": 1, "n": {"ok": [{"v": 2}]}}


# --- Claude Desktop çekirdek akış ------------------------------------------------------------

LIFE = ("# Deniz Yılmaz\nÖrnek Yazılım'da backend stajyeri olarak Python ve FastAPI ile REST servisleri "
        "geliştirdi. Docker ile servisleri paketledi. PostgreSQL kullandı.\nEge Üniversitesi Bilgisayar "
        "Mühendisliği.")
JOB_DESC = ("We are hiring a backend developer.\nRequirements:\n- Python and FastAPI experience\n"
            "- Docker\n- Terraform\n- PostgreSQL\n")


@pytest.fixture
def desk(env, monkeypatch, tmp_path):
    from app.apply import applicant
    from app.config import settings as cfg
    from app.knowledge import store as k

    inv = Path(__file__).resolve().parents[1] / "app" / "cv" / "cv_inventory.example.yaml"
    monkeypatch.setattr(cfg, "CV_INVENTORY_PATH", str(inv))
    monkeypatch.setattr(cfg, "CV_PATH", str(tmp_path / "yok.pdf"))
    k.add_document("hayat.md", LIFE.encode())
    applicant.set_applicant({"first_name": "Deniz", "last_name": "Yılmaz", "email": "deniz@example.com"})
    from app.jobs.service import cv_context, job_text, score_text
    job = JobPosting(id="j2", external_id="e2", source="test", title="Backend Developer",
                     company="Örnek Teknoloji", url="https://example.com/j2", description=JOB_DESC,
                     location="İzmir")
    ctx = cv_context(str(inv))
    ats = score_text(ctx, job_text(job), title=job.title, location=job.location)
    asyncio.run(env.job_store.upsert([job.model_copy(update={"ats": ats, "ats_score": ats["base"]["score"]})]))
    # Sağlayıcı sayacı: herhangi bir yapay zeka yolu çağrılırsa sayılır.
    calls = []

    async def boom(*a, **kw):
        calls.append(a[:1])
        raise AssertionError("sağlayıcı çağrıldı")
    import app.ai.router as router
    import app.ai.grounding as grounding
    import app.ai.style as style
    monkeypatch.setattr(router, "run_task", boom)
    monkeypatch.setattr(grounding, "_llm_validate", boom)
    monkeypatch.setattr(style, "enforce_style", boom)

    async def fake_pdf(cv, applicant_, lang, out):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(b"%PDF-1.4 sahte")
        return {"fits_one_page": True}
    import app.apply.cvpdf as cvpdf
    monkeypatch.setattr(cvpdf, "render_packet_pdf", fake_pdf)
    return types.SimpleNamespace(calls=calls, ats=ats)


CV_MD = """# Backend Developer | Python, FastAPI
Python ve FastAPI ile REST servisleri geliştirdi.
## Deneyim
### Backend Stajyeri | Örnek Yazılım | 2025
- Python ve FastAPI ile REST servisleri geliştirdi.
- Google'da Kafka ile 5 milyon kullanıcıya hizmet veren sistemi tasarladı.
## Beceriler
- Diller: Python, Rust
## Eğitim
### Ege Üniversitesi | Bilgisayar Mühendisliği | 2026
"""


def test_get_ats_and_cv_inputs_shape(env, desk):
    a = call(env, "get_ats", {"job_id": "j2"})
    assert a["ok"] and set(a) >= {"base", "potential", "missing", "packet", "score"}
    assert a["base"]["source"] == "inventory" and a["packet"] is None
    assert "Terraform" in a["missing"]
    assert a["potential"]["score"] >= a["base"]["score"]
    i = call(env, "get_cv_inputs", {"job_id": "j2"})
    assert i["ok"] and i["gereksinimler"] and len(i["gereksinimler"]) <= 12
    assert any("Terraform" in g for g in i["gereksinimler"])
    assert "FastAPI" in " ".join(i["eklenecek_beceriler"]) and "Terraform" in i["eksik_yazma"]
    assert i["hayat_belgesi"] and all(len(h["metin"]) <= 600 for h in i["hayat_belgesi"])
    assert i["kurallar"] and "## Deneyim" in i["cv_bicimi"]
    assert len(json.dumps(i, ensure_ascii=False)) < 6000  # kısa bağlam
    # eski biçim: yalnız tailored alanı
    asyncio.run(env.job_store.update("j1", {"ats": {"tailored": {"score": 40, "matched_labels": ["Python"]}}}))
    old = call(env, "get_ats", {"job_id": "j1"})
    assert old["base"]["score"] == 40 and old["matched"] == ["Python"]
    assert call(env, "get_ats", {"job_id": "yok"})["ok"] is False


def test_save_packet_text_code_only(env, desk):
    from app.apply import packets
    r = call(env, "save_packet_text", {"job_id": "j2", "cv_markdown": CV_MD,
                                       "cover_letter": "Python ve FastAPI ile REST servisleri geliştirdim."})
    assert r["ok"], r
    assert desk.calls == [] and r["ai_calls"] == 0
    texts = " ".join(d["metin"] for d in r["dropped"])
    assert "Google" in texts and "Rust" in texts  # uydurma cümle ve beceri düştü
    assert r["ats_before"] == desk.ats["base"]["score"]
    assert r["ats_after"] is not None and r["ats_after"] >= r["ats_before"], (r, packets.get_packet_for_job("j2")["cv"])
    assert r["pdf_url"].startswith(BASE + "/api/packets/") and r["pdf_url"].endswith("/cv.pdf")
    p = packets.get_packet_for_job("j2")
    assert p["status"] == "ready" and p["id"] == r["packet_id"]
    assert not any("Google" in b for e in p["cv"]["experience"] for b in e["bullets"])
    assert "Rust" not in json.dumps(p["cv"]["skills"])
    a = call(env, "get_ats", {"job_id": "j2"})
    assert a["packet"]["score"] == r["ats_after"] and a["packet"]["ai_calls"] == 0
    assert call(env, "save_packet_text", {"job_id": "j2", "cv_markdown": " "})["ok"] is False


def test_prepare_apply_note_and_no_apply(env, desk):
    p = call(env, "prepare_apply", {"job_id": "j2"})
    assert p["ok"] and p["paket"] is None and p["basvuru_adresi"] == "https://example.com/j2"
    assert "Başvurdum" in p["not"] and "sen bas" in p["not"]
    call(env, "save_packet_text", {"job_id": "j2", "cv_markdown": CV_MD})
    p = call(env, "prepare_apply", {"job_id": "j2"})
    assert p["paket"]["status"] == "ready" and p["paket"]["cv_pdf"].endswith("/cv.pdf")
    assert p["zaten_basvuruldu"] is False


def test_campaign_tools_draft_only(env, desk, monkeypatch):
    from app.campaign import parks
    from app.outreach import store as oq
    lp = call(env, "list_parks")
    assert lp["ok"] and lp["parklar"] and {"slug", "ad", "sehir", "firma"} <= set(lp["parklar"][0])
    slug = "izmir_bilimpark"
    with sqlite3.connect(env.db) as c:
        c.execute("INSERT INTO companies (id, name, source, sector, description, contact_email) VALUES (?,?,?,?,?,?)",
                  ("c1", "Örnek Bilişim", slug, "Yazılım", "Python ile backend yazılımı", "ik@ornekbilisim.com"))
    cid = next(x["id"] for x in parks.user_companies() if x["name"] == "Örnek Bilişim")
    cand = call(env, "campaign_candidates", {"slugs": [slug], "limit": 5})
    assert cand["ok"] and isinstance(cand["adaylar"], list)
    assert call(env, "campaign_candidates", {"slugs": ["yok_park"]})["ok"] is False
    body = ("Merhaba, Python ve FastAPI ile REST servisleri geliştirdim. "
            "Google'da 5 milyon kullanıcılı sistemi yönettim.")
    r = call(env, "save_campaign_draft", {"company_id": cid, "subject": "Backend stajı", "body": body})
    assert r["ok"] and r["durum"] == "draft" and desk.calls == []
    assert any("Google" in d["metin"] for d in r["dropped"])
    items = oq.list_items()
    assert [i["status"] for i in items] == ["draft"] and "Google" not in items[0]["body"]
    assert call(env, "save_campaign_draft", {"company_id": cid, "subject": "x", "body": "y"})["ok"] is False
    assert call(env, "save_campaign_draft", {"company_id": "yok", "subject": "x", "body": "y"})["ok"] is False
