"""Yerel MCP (Claude Desktop, stdio): araçlar, güvenlik sınırları, stdio giriş noktası ve
claude_desktop_config.json yazıcısı.

Her test geçici veritabanı ve geçici yapılandırma dizini kullanır; gerçek veriye ve kullanıcının
~/.config/Claude dosyasına yazılmaz. Kişi sahtedir.
"""

from __future__ import annotations

import ast
import asyncio
import json
import os
import re
import sqlite3
import sys
import types
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from mcp import Client, StdioServerParameters, stdio_client

from app.jobs.models import JobPosting, JobStore
from app.mcp import claude_config
from app.mcp import tools as mcp_tools
from app.platform import db as platform_db
from app.storage.db import DatabaseManager

BACKEND = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8765"  # yerel uygulama adresi (TPH_APP_URL)


@pytest.fixture(autouse=True)
def _no_real_claude_config(tmp_path, monkeypatch):
    """Hiçbir test gerçek ~/.config/Claude'a yazamasın."""
    monkeypatch.setenv("TPH_CLAUDE_CONFIG_DIR", str(tmp_path / "claude_cfg"))


@pytest.fixture
def env(tmp_path, monkeypatch):
    dbp = str(tmp_path / "t.db")
    platform_db.set_db_path(dbp)
    from app.config import settings as cfg
    monkeypatch.setattr(cfg, "DATA_DIR", str(tmp_path))
    monkeypatch.setenv("TPH_APP_URL", BASE)
    monkeypatch.setattr(mcp_tools, "get_job_store", lambda: job_store)
    db = DatabaseManager(db_path=dbp)
    monkeypatch.setattr(mcp_tools, "get_db", lambda: db)
    job_store = JobStore(dbp)
    from app.ai import search_profile
    from app.ai.providers import registry
    from app.knowledge import store as kstore
    registry.init()
    search_profile.init()
    kstore.init()
    asyncio.run(db.init_db())
    asyncio.run(job_store.init())
    asyncio.run(job_store.upsert([JobPosting(
        id="j1", external_id="e1", source="test", title="Backend Developer", company="Örnek A.Ş.",
        url="https://example.com/j1", description="Python FastAPI ilanı", location="Ankara")]))
    yield types.SimpleNamespace(db=dbp, job_store=job_store)
    platform_db.set_db_path(None)


def call(env, name, args=None):
    """Araç çağrısı: süreç içi gerçek MCP istemcisi (protokol + şema doğrulaması dahil)."""
    async def go():
        async with Client(mcp_tools.build_server()) as client:
            res = await client.call_tool(name, args or {})
            if res.structured_content is not None:
                return res.structured_content
            assert not res.is_error, res.content
            return json.loads(res.content[0].text)
    return asyncio.run(go())


# --- stdio giriş noktası (alt süreç, gerçek MCP istemcisi) -----------------------------------

def test_stdio_lists_tools_and_calls_one(tmp_path):
    data = tmp_path / "veri"
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "app.mcp.stdio"], cwd=str(BACKEND),
        env={"DATA_DIR": str(data), "PYTHONPATH": str(BACKEND), "HOME": str(tmp_path),
             "TPH_CLAUDE_CONFIG_DIR": str(tmp_path / "claude_cfg")})
    errlog = open(tmp_path / "stderr.log", "w+")

    async def go():
        async with Client(stdio_client(params, errlog=errlog)) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            res = await client.call_tool("search_jobs", {})
            return names, res
    try:
        names, res = asyncio.run(asyncio.wait_for(go(), 120))
    except BaseException:
        errlog.seek(0)
        print(errlog.read()[-4000:])
        raise
    assert names == set(mcp_tools.ALLOWED_TOOLS)
    assert not res.is_error, res.content
    out = res.structured_content or json.loads(res.content[0].text)
    assert out["toplam"] == 0 and out["ilanlar"] == []
    assert data.exists()  # veri env DATA_DIR'e gitti


def test_pyproject_declares_script():
    txt = (BACKEND / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'techparkhunter-mcp\s*=\s*"app\.mcp\.stdio:main"', txt)


# --- claude_desktop_config.json yazıcısı ---------------------------------------------------

def test_config_dir_per_os(tmp_path):
    h = Path("/home/deniz")
    assert claude_config.config_dir("linux", {}, h) == h / ".config" / "Claude"
    assert claude_config.config_dir("darwin", {}, h) == h / "Library" / "Application Support" / "Claude"
    assert claude_config.config_dir("win32", {"APPDATA": r"C:\Users\deniz\AppData\Roaming"}, h) == \
        Path(r"C:\Users\deniz\AppData\Roaming") / "Claude"
    assert claude_config.config_dir("linux", {"TPH_CLAUDE_CONFIG_DIR": str(tmp_path)}, h) == tmp_path


def test_config_dir_windows_store_version(tmp_path):
    roaming, local = tmp_path / "Roaming", tmp_path / "Local"
    env = {"APPDATA": str(roaming), "LOCALAPPDATA": str(local)}
    default = roaming / "Claude"
    new = local / "Claude-Data" / "claude_abc123"
    old = local / "Packages" / "Claude_abc123" / "LocalCache" / "Roaming" / "Claude"
    for d in (default, new, old):
        d.mkdir(parents=True)

    def used(d, t):
        (d / "Preferences").write_text("{}")
        os.utime(d / "Preferences", (t, t))

    # Yalnız bizim yazdığımız dosya Claude'un o klasörü kullandığını göstermez.
    (default / claude_config.FILE_NAME).write_text("{}")
    assert claude_config.config_dir("win32", env, tmp_path) == default
    used(old, 1000)
    assert claude_config.config_dir("win32", env, tmp_path) == old
    used(new, 2000)
    assert claude_config.config_dir("win32", env, tmp_path) == new
    used(default, 3000)  # klasik kurulum daha yeni kullanılmış
    assert claude_config.config_dir("win32", env, tmp_path) == default


def test_config_dir_never_real_home_in_tests():
    assert claude_config.config_path() == Path(os.environ["TPH_CLAUDE_CONFIG_DIR"]) / claude_config.FILE_NAME


def test_connect_creates_then_backs_up_and_keeps_others(tmp_path):
    p = tmp_path / "c" / "claude_desktop_config.json"
    r = claude_config.connect(tmp_path / "veri", "http://127.0.0.1:8765", path=p)
    assert r["ok"] and r["created"] and r["backup_path"] is None
    e = json.loads(p.read_text())["mcpServers"]["techparkhunter"]
    assert e["args"][-2:] == ["-m", "app.mcp.stdio"] and Path(e["command"]).is_absolute()
    assert e["env"]["DATA_DIR"] == str((tmp_path / "veri").resolve())
    assert e["env"]["TPH_APP_URL"] == "http://127.0.0.1:8765"

    other = {"command": "npx", "args": ["-y", "baska-sunucu"]}
    data = json.loads(p.read_text())
    data["mcpServers"]["baska"] = other
    data["mcpServers"]["techparkhunter"] = {"command": "eski"}
    data["globalShortcut"] = "Ctrl+Space"
    p.write_text(json.dumps(data))
    before = p.read_text()
    r = claude_config.connect(tmp_path / "veri", path=p)
    assert r["changed"] and not r["created"]
    assert Path(r["backup_path"]).read_text() == before
    assert re.search(r"claude_desktop_config\.json\.bak-\d{8}-\d{6}", r["backup_path"])
    after = json.loads(p.read_text())
    assert after["mcpServers"]["baska"] == other and after["globalShortcut"] == "Ctrl+Space"
    assert after["mcpServers"]["techparkhunter"]["command"] != "eski"


def test_connect_invalid_json_untouched(tmp_path):
    p = tmp_path / "claude_desktop_config.json"
    p.write_text('{"mcpServers": {"baska": ')
    with pytest.raises(claude_config.ConfigError):
        claude_config.connect(tmp_path, path=p)
    assert p.read_text() == '{"mcpServers": {"baska": '
    assert list(tmp_path.glob("*.bak-*")) == []
    st = claude_config.status(p)
    assert st["valid"] is False and st["connected"] is False and st["error"]


def test_routes_status_and_connect(tmp_path, monkeypatch):
    from app.mcp import routes
    from app.platform import tenancy

    monkeypatch.setattr(tenancy, "root_data_dir", lambda: tmp_path / "veri")
    app = FastAPI()
    app.include_router(routes.router, prefix="/api/claude-desktop")
    c = TestClient(app)
    s = c.get("/api/claude-desktop/status").json()
    assert s["connected"] is False and s["exists"] is False and "search_jobs" in s["tools"]
    r = c.post("/api/claude-desktop/connect")
    assert r.status_code == 200 and r.json()["ok"] and r.json()["connected"] is True
    s = c.get("/api/claude-desktop/status").json()
    assert s["connected"] and s["entry"]["args"][-1] == "app.mcp.stdio"
    cfg = Path(os.environ["TPH_CLAUDE_CONFIG_DIR"]) / claude_config.FILE_NAME
    assert json.loads(cfg.read_text())["mcpServers"]["techparkhunter"]["env"]["TPH_APP_URL"] == "http://testserver"
    cfg.write_text("bozuk{")
    r = c.post("/api/claude-desktop/connect")
    assert r.status_code == 409 and cfg.read_text() == "bozuk{"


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
    # tüm paket (stdio, claude_config, routes dahil); yalnızca tools.py'deki izinli içe aktarmalar hariç
    for f in MCP_DIR.glob("*.py"):
        src = _code_only(f.read_text(encoding="utf-8"))
        if f.name == "app_api.py":
            # API köprüsü kapalı uçları adlarıyla listeler (POLICY); davranışı aşağıdaki köprü
            # testleri doğrular. Burada yalnız yasaklı modül içe aktarmadığı denetlenir.
            imports = re.findall(r"^\s*(?:from|import) ([\w.]+)", src, re.M)
            assert all(not re.search(r"secrets|settings|providers|outreach|email|live|browser", m)
                       for m in imports), imports
            continue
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


def test_campaign_draft_keeps_greeting_city_and_recheck_on_edit(env, desk, monkeypatch):
    """Hitap, şehir ve cümle başı kelimeleri silinmez; düzenlenen taslağın uyarısı yeni metne göre yenilenir."""
    from app.campaign import parks
    from app.outreach import routes as oq_routes
    from app.outreach import store as oq

    slug = "izmir_bilimpark"
    with sqlite3.connect(env.db) as c:
        c.execute("INSERT INTO companies (id, name, source, sector, description, contact_email) VALUES (?,?,?,?,?,?)",
                  ("c2", "Örnek Yapay Zeka", slug, "Yazılım", "Python ile veri", "ik@ornekyz.com"))
    cid = next(x["id"] for x in parks.user_companies() if x["name"] == "Örnek Yapay Zeka")
    body = ("Merhaba Yusuf Bey,\n\nPython ve FastAPI ile REST servisleri geliştirdim. İzmir Bilimpark'taki ekibinize "
            "katılmak isterim. İsterseniz Salı günü kısa bir görüşme yapabiliriz.\n\n"
            "Google'da 5 milyon kullanıcılı sistemi yönettim.")
    r = call(env, "save_campaign_draft", {"company_id": cid, "subject": "Backend", "body": body})
    assert r["ok"], r
    assert [d["metin"] for d in r["dropped"]] == ["Google'da 5 milyon kullanıcılı sistemi yönettim."]
    item = oq.get(r["id"])
    for kept in ("Yusuf Bey", "İzmir Bilimpark'taki ekibinize", "İsterseniz Salı"):
        assert kept in item["body"], kept
    assert any(w.startswith("İnceleme sorun buldu") for w in item["warnings"])

    app = FastAPI()
    app.include_router(oq_routes.router, prefix="/api")
    with TestClient(app) as client:
        # Kullanıcı (ya da onun isteğiyle Claude) metni düzeltti: eski uyarı kalkar, metin aynen kalır.
        clean = item["body"]
        res = client.patch(f"/api/queue/{r['id']}", json={"body": clean})
        assert res.status_code == 200, res.text
        got = oq.get(r["id"])
        assert got["body"] == clean and not any(w.startswith("İnceleme") for w in got["warnings"])
        assert got["review"]["ok"] is True and got["review"]["rechecked"] is True
        # Uydurma kurum eklenirse uyarı geri gelir ama metne dokunulmaz.
        bad = clean.replace("Python ve FastAPI", "Kuzey Yazılım'da Python ve FastAPI")
        assert client.patch(f"/api/queue/{r['id']}", json={"body": bad}).status_code == 200
        got = oq.get(r["id"])
        assert got["body"] == bad and any("Kuzey Yazılım" in w for w in got["warnings"])


# --- kurulum araçları: mevcut CV, Hayat Belgesi dosyaları, başvuran bilgileri -------------------

def test_instructions_describe_flow_and_setup():
    text = mcp_tools.INSTRUCTIONS
    for name in ("search_jobs", "get_ats", "get_cv_inputs", "save_packet_text", "prepare_apply",
                 "upload_cv", "add_life_document", "update_applicant_info", "save_campaign_draft"):
        assert name in text and name in mcp_tools.ALLOWED_TOOLS, name


def test_upload_cv_from_local_path(env, tmp_path, monkeypatch):
    from app.config import settings as cfg
    from tests.test_core_ai import _tiny_pdf

    monkeypatch.setattr(cfg, "CV_PATH", str(tmp_path / "profile" / "cv.pdf"))
    assert call(env, "get_cv")["cv"]["present"] is False

    src = tmp_path / "Deniz_CV.pdf"
    src.write_bytes(_tiny_pdf("Deniz Yilmaz Skills: Python, FastAPI, PostgreSQL"))
    out = call(env, "upload_cv", {"file_path": str(src)})
    assert out["ok"], out
    assert out["cv"]["present"] and out["cv"]["filename"] == "Deniz_CV.pdf"
    assert "Python" in out["cv"]["skills"]
    assert isinstance(out["yeniden_puanlanan_ilan"], int)
    assert (tmp_path / "profile" / "cv.pdf").read_bytes() == src.read_bytes()

    # ~ genişler
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert call(env, "upload_cv", {"file_path": "~/Deniz_CV.pdf"})["ok"]


@pytest.mark.parametrize("make,msg", [
    (lambda d: "", "boş"),
    (lambda d: "Deniz_CV.pdf", "Tam dosya yolu"),
    (lambda d: str(d / "yok.pdf"), "bulunamadı"),
    (lambda d: str(d), "dosya değil"),
    (lambda d: (d / "cv.txt").write_text("metin") and str(d / "cv.txt"), "İzinli"),
    (lambda d: (d / "sahte.pdf").write_bytes(b"merhaba") and str(d / "sahte.pdf"), "PDF"),
    (lambda d: (d / "buyuk.pdf").write_bytes(b"%PDF" + b"0" * (5 * 1024 * 1024 + 1))
     and str(d / "buyuk.pdf"), "5 MB"),
])
def test_upload_cv_rejects_bad_files(env, tmp_path, monkeypatch, make, msg):
    from app.config import settings as cfg

    monkeypatch.setattr(cfg, "CV_PATH", str(tmp_path / "profile" / "cv.pdf"))
    d = tmp_path / "girdi"
    d.mkdir()
    out = call(env, "upload_cv", {"file_path": make(d)})
    assert out["ok"] is False and msg in out["mesaj"], out
    assert not (tmp_path / "profile" / "cv.pdf").exists()


def test_add_life_document_from_path(env, tmp_path):
    doc = tmp_path / "hayat.md"
    doc.write_text("# Deniz Yılmaz\n\nGönüllü Kod Kulübü, 2021: Python atölyeleri.", encoding="utf-8")
    out = call(env, "add_life_document", {"file_path": str(doc)})
    assert out["ok"] and out["belge"]["filename"] == "hayat.md", out
    assert [d["filename"] for d in call(env, "list_life_documents")["belgeler"]] == ["hayat.md"]
    assert call(env, "add_life_document", {"file_path": str(doc)})["ok"] is False  # yineleme
    hits = call(env, "search_life_document", {"query": "Kod Kulübü"})["sonuclar"]
    assert hits and hits[0]["belge"] == "hayat.md"
    bad = tmp_path / "resim.png"
    bad.write_bytes(b"\x89PNG")
    assert call(env, "add_life_document", {"file_path": str(bad)})["ok"] is False


def test_applicant_info_update_merges_and_refuses_sensitive(env):
    out = call(env, "update_applicant_info", {"values": {"first_name": "Deniz", "last_name": "Yılmaz",
                                                           "email": "deniz@example.com"}})
    assert out["ok"] and out["bilgiler"]["email"] == "deniz@example.com"
    out = call(env, "update_applicant_info", {"values": {"city": "Ankara"}})
    assert out["bilgiler"]["first_name"] == "Deniz" and out["bilgiler"]["city"] == "Ankara"
    for bad in ({"tc": "1"}, {"password": "x"}, {"bilinmeyen": "x"}):
        assert call(env, "update_applicant_info", {"values": bad})["ok"] is False
    got = call(env, "get_applicant_info")
    assert got["bilgiler"]["last_name"] == "Yılmaz" and "tc" not in got["bilgiler"]
    assert {f["key"] for f in got["alanlar"]} >= {"first_name", "email", "phone"}


# --- uygulama API köprüsü (app_endpoints, app_endpoint_info, app_api) ------------------------

from app.mcp import app_api as bridge  # noqa: E402

BLOCKED = [("POST", "/api/ai/send-email"), ("POST", "/api/queue/approve"), ("POST", "/api/queue/approve/"),
           ("POST", "/api/queue/linkedin/resume"), ("POST", "/api/queue/retry-now"),
           ("PUT", "/api/secrets/gmail_app_password"),
           ("DELETE", "/api/secrets/x"), ("POST", "/api/ai/providers"), ("GET", "/api/export"),
           ("POST", "/api/import"),
           ("POST", "/api/outreach/send-all"), ("POST", "/api/jobs/1/submit"), ("GET", "/api/queue/approve?x=1")]
OPEN = [("GET", "/api/search-plan"), ("PUT", "/api/search-plan"), ("POST", "/api/search-plan/suggest"),
        ("POST", "/api/search/runs"), ("PUT", "/api/settings"), ("GET", "/api/secrets"),
        ("GET", "/api/ai/providers"), ("POST", "/api/alerts/3/approve"), ("PATCH", "/api/queue/5"),
        ("DELETE", "/api/knowledge/docs/2"), ("POST", "/api/packets/p1/applied")]


@pytest.mark.parametrize("method,path", BLOCKED)
def test_bridge_blocks_send_secrets_and_bulk_data(method, path):
    assert bridge.blocked(method, path), (method, path)


@pytest.mark.parametrize("method,path", OPEN)
def test_bridge_opens_everything_else(method, path):
    assert bridge.blocked(method, path) is None, (method, path)


def test_bridge_policy_against_real_app_routes():
    from app.main import app as real_app

    eps = bridge.endpoints(real_app.openapi())
    assert len(eps) > 80
    by = {(e["method"], e["path"]): e for e in eps}
    for key in [("POST", "/api/ai/send-email"), ("POST", "/api/queue/approve"),
                ("PUT", "/api/secrets/{name}"), ("POST", "/api/ai/providers"), ("GET", "/api/export")]:
        assert "kapali" in by[key], key
    for key in [("GET", "/api/search-plan"), ("PUT", "/api/search-plan"), ("POST", "/api/search/runs"),
                ("PUT", "/api/settings"), ("POST", "/api/campaign/scan")]:
        assert "kapali" not in by[key], key
    for e in eps:  # yolda gönderme/onay geçen her uç kapalı (alarm onayı hariç)
        if re.search(r"send|submit|approve", e["path"]) and not e["path"].startswith("/api/alerts/"):
            assert "kapali" in e, e


@pytest.fixture
def mini(monkeypatch):
    """Köprünün konuştuğu sahte uygulama (ASGI); gerçek ağ ya da süreç yok."""
    import httpx
    from fastapi import Body
    from fastapi.responses import Response

    hits: list[str] = []
    m = FastAPI()

    @m.get("/api/search-plan", summary="Get Plan")
    async def get_plan():
        hits.append("get")
        return {"plan": {"roles": ["Backend Developer"], "cities": ["Ankara"]}}

    @m.put("/api/search-plan", summary="Put Plan")
    async def put_plan(data: dict = Body(...)):
        hits.append("put")
        return {"saved": data}

    @m.get("/api/cv/file")
    async def pdf():
        return Response(b"%PDF-1.4 sahte", media_type="application/pdf")

    @m.post("/api/queue/approve")
    async def approve():
        hits.append("approve")
        return {"ok": True}

    url = "http://127.0.0.1:8765"
    monkeypatch.setattr(bridge, "running_url", lambda: url)
    monkeypatch.setattr(bridge, "client", lambda base: httpx.AsyncClient(
        transport=httpx.ASGITransport(app=m), base_url=base))
    return hits


def test_bridge_calls_app_and_respects_policy(env, mini):
    out = call(env, "app_api", {"method": "GET", "path": "/api/search-plan"})
    assert out["ok"] and out["veri"]["plan"]["cities"] == ["Ankara"]
    out = call(env, "app_api", {"method": "PUT", "path": "/api/search-plan",
                                "body": {"roles": ["Data Engineer"]}})
    assert out["ok"] and out["veri"]["saved"] == {"roles": ["Data Engineer"]}
    out = call(env, "app_api", {"method": "GET", "path": "/api/cv/file"})
    assert out["icerik_turu"].startswith("application/pdf") and out["boyut"] > 0 and "veri" not in out
    out = call(env, "app_api", {"method": "POST", "path": "/api/queue/approve", "body": {"ids": [1]}})
    assert out["ok"] is False and out["kapali"]
    for bad in ("/api/queue/%61pprove", "/api/../queue/approve", "api/search-plan", "//x/api/a",
                "http://example.com/api/x"):
        assert call(env, "app_api", {"method": "POST", "path": bad})["ok"] is False, bad
    assert call(env, "app_api", {"method": "TRACE", "path": "/api/search-plan"})["ok"] is False
    assert mini == ["get", "put"]  # onay ucu hiç çağrılmadı


def test_bridge_endpoint_list_and_info(env, mini):
    out = call(env, "app_endpoints", {"search": "plan"})
    assert {(e["method"], e["path"]) for e in out["uclar"]} == {("GET", "/api/search-plan"),
                                                                ("PUT", "/api/search-plan")}
    allq = {e["path"]: e for e in call(env, "app_endpoints")["uclar"]}
    assert "kapali" in allq["/api/queue/approve"]
    info = call(env, "app_endpoint_info", {"method": "PUT", "path": "/api/search-plan"})["uc"]
    assert info["govde"]["type"] == "object"
    assert "/api/search-plan" in info["sozlesme"]  # docs/api_contract.md bölümü
    assert call(env, "app_endpoint_info", {"method": "GET", "path": "/api/yok"})["ok"] is False


def test_bridge_starts_backend_without_window_when_closed(monkeypatch, tmp_path):
    from app.config import settings as cfg

    monkeypatch.setattr(cfg, "DATA_DIR", str(tmp_path))
    started: dict = {}
    urls = iter([None, None, "http://127.0.0.1:8766"])
    monkeypatch.setattr(bridge, "running_url", lambda: next(urls))
    monkeypatch.setattr(bridge.time, "sleep", lambda s: None)

    def fake_popen(args, **kw):
        started.update(args=args, **kw)

    monkeypatch.setattr(bridge.subprocess, "Popen", fake_popen)
    assert bridge.app_url() == "http://127.0.0.1:8766"
    assert started["args"][1:] == ["-m", "app.serve"]
    if sys.platform == "win32":
        assert started.get("creationflags") and "start_new_session" not in started
    else:
        assert started.get("start_new_session") is True
    assert started["stdin"] == bridge.subprocess.DEVNULL
    # stdout MCP protokolü: alt sürecin çıktısı günlüğe gider.
    assert started["stdout"] is not None and started["stdout"] is started["stderr"]
    with pytest.raises(RuntimeError):
        monkeypatch.setattr(bridge, "running_url", lambda: None)
        bridge.app_url(start=False)


def test_campaign_tools_skip_and_warn_unverified_site(env, desk):
    """Doğrulanmamış siteli firma aday olmaz (elenen: doğrulanmamış site); taslak yazılırsa uyarı döner."""
    from app.campaign import parks
    from app.outreach import store as oq
    slug = "izmir_bilimpark"
    parks.user_companies()  # doğrulama sütunları eklenir
    with sqlite3.connect(env.db) as c:
        c.execute("INSERT INTO companies (id, name, source, sector, description, website, contact_email, "
                  "website_source, website_verified, website_confidence) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  ("u1", "Örnek Labs", slug, "Yazılım", "Python ile backend", "https://www.ornek.com.tr",
                   "info@ornek.com.tr", "domain_guess", 0, 0.2))
    cand = call(env, "campaign_candidates", {"slugs": [slug], "limit": 5})
    assert cand["ok"] and all(a["company_id"] != "u1" for a in cand["adaylar"])
    assert cand["elenen"].get("doğrulanmamış site") == 1
    r = call(env, "save_campaign_draft", {"company_id": "u1", "subject": "Backend stajı",
                                          "body": "Merhaba, Python ile REST servisleri geliştirdim."})
    assert r["ok"] and r["uyari"] and "doğrulanmamış" in r["uyari"][0]
    assert any(w.startswith("doğrulanmamış site") for w in oq.list_items()[0]["warnings"])


def test_server_entry_bundled_python_skips_uv(tmp_path, monkeypatch):
    # Windows kurulumuna gömülü Python (<uygulama>/python): PATH'te uv olsa da kendi python'u kullanılır.
    bundled = claude_config.BACKEND_DIR.parent / "python"
    monkeypatch.setattr(claude_config.sys, "prefix", str(bundled))
    monkeypatch.setattr(claude_config.sys, "base_prefix", str(bundled))
    monkeypatch.setattr(claude_config.shutil, "which", lambda name: "/usr/bin/uv")
    entry = claude_config.server_entry(tmp_path)
    assert entry["args"] == ["-m", claude_config.MODULE]
    assert entry["env"]["PYTHONPATH"] == str(claude_config.BACKEND_DIR)
    assert claude_config.is_bundled_python(bundled)
    assert not claude_config.is_bundled_python(tmp_path)
