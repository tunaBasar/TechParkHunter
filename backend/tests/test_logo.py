"""Logo ucu ve company_domain: sahte DNS ve sahte HTTP, ağ yok."""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.jobs import logo
from app.jobs.company_domain import company_domain, domain_from_url, name_key, normalize_host

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100


@pytest.fixture
def net(monkeypatch):
    """dns: host -> ip listesi; pages: url -> (status, headers, body). Çağrılan URL'ler `calls`."""
    state = {"dns": {}, "pages": {}, "calls": [], "resolved": []}

    async def resolve(host):
        state["resolved"].append(host)
        return state["dns"].get(host, ["93.184.216.34"])

    async def http_get(url, limit, timeout):
        state["calls"].append(url)
        return state["pages"].get(url, (404, {}, b""))

    monkeypatch.setattr(logo, "resolve", resolve)
    monkeypatch.setattr(logo, "http_get", http_get)
    return state


@pytest.fixture
def client(tmp_path):
    from fastapi import FastAPI

    from app.api.deps import get_db, get_job_store
    from app.api.routes import jobs as jobs_routes, logo as logo_routes
    from app.jobs.models import JobStore
    from app.storage.db import DatabaseManager

    store, db = JobStore(str(tmp_path / "j.db")), DatabaseManager(str(tmp_path / "c.db"))
    asyncio.run(store.init())
    asyncio.run(db.init_db())
    app = FastAPI()
    app.include_router(logo_routes.router, prefix="/api/logo")
    app.include_router(jobs_routes.router, prefix="/api/jobs")
    app.dependency_overrides[get_job_store] = lambda: store
    app.dependency_overrides[get_db] = lambda: db
    c = TestClient(app)
    c.store, c.db = store, db
    return c


def img(body=PNG, ctype="image/png"):
    return 200, {"content-type": ctype}, body


def get(domain):
    return asyncio.run(logo.get_logo(domain))


def test_normalize_host():
    assert normalize_host("Example.COM") == "example.com"
    for bad in ("127.0.0.1", "::1", "[::1]", "10.0.0.1", "example.com:8080", "localhost", "a_b.com",
                "http://example.com", "example.com/x", "user@example.com", "", "1.2.3.4.5"):
        assert normalize_host(bad) is None, bad


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "169.254.169.254", "::1", "192.168.0.5",
                                "172.16.0.1", "0.0.0.0", "100.64.0.1", "fe80::1", "::ffff:127.0.0.1", "fc00::1"])
def test_private_ips_rejected(net, ip):
    net["dns"]["evil.com"] = net["dns"]["www.evil.com"] = [ip]
    net["pages"]["https://evil.com/favicon.ico"] = img()
    assert get("evil.com") == ("miss",)
    assert net["calls"] == []


def test_mixed_dns_with_private_rejected(net):
    net["dns"]["evil.com"] = net["dns"]["www.evil.com"] = ["93.184.216.34", "10.0.0.1"]
    assert get("evil.com") == ("miss",)
    assert net["calls"] == []


def test_ip_literals_never_fetched(net):
    for d in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "[::1]"):
        assert get(d) == ("invalid",)
    assert net["calls"] == [] and net["resolved"] == []


def test_favicon_found_and_icon_link_preferred(net):
    html = b'<html><head><link rel="icon" href="/a.png"><link rel="apple-touch-icon" href="/t.png"></head>'
    net["pages"]["https://acme.com/"] = (200, {"content-type": "text/html"}, html)
    net["pages"]["https://acme.com/t.png"] = img()
    r = get("acme.com")
    assert r == ("hit", PNG, "image/png")
    assert "https://acme.com/a.png" not in net["calls"]


def test_www_fallback(net):
    net["pages"]["https://www.acme.com/favicon.ico"] = img()
    assert get("acme.com")[0] == "hit"


def test_redirect_to_other_host_refused(net):
    net["pages"]["https://acme.com/favicon.ico"] = (302, {"location": "https://evil.com/x.png"}, b"")
    net["pages"]["https://evil.com/x.png"] = img()
    assert get("acme.com") == ("miss",)
    assert "https://evil.com/x.png" not in net["calls"]


def test_redirect_to_private_ip_refused_each_hop(net):
    net["pages"]["https://acme.com/favicon.ico"] = (301, {"location": "https://www.acme.com/f.ico"}, b"")
    net["pages"]["https://www.acme.com/f.ico"] = img()
    net["dns"]["www.acme.com"] = ["127.0.0.1"]
    assert get("acme.com") == ("miss",)
    assert "https://www.acme.com/f.ico" not in net["calls"]


def test_redirect_limit(net):
    for i in range(6):
        net["pages"][f"https://acme.com/favicon.ico" if i == 0 else f"https://acme.com/r{i}"] = \
            (302, {"location": f"https://acme.com/r{i + 1}"}, b"")
    net["pages"]["https://acme.com/r6"] = img()
    assert get("acme.com") == ("miss",)
    assert "https://acme.com/r4" not in net["calls"]


def test_redirect_within_limit_ok(net):
    net["pages"]["https://acme.com/favicon.ico"] = (302, {"location": "https://www.acme.com/f.png"}, b"")
    net["pages"]["https://www.acme.com/f.png"] = img()
    assert get("acme.com")[0] == "hit"


def test_type_and_size_limits(net):
    net["pages"]["https://acme.com/favicon.ico"] = (200, {"content-type": "text/html"}, PNG)
    assert get("acme.com") == ("miss",)
    big = PNG + b"0" * logo.MAX_BYTES
    net["pages"]["https://acme.com/favicon.ico"] = img(big)
    logo_dir = logo.cache_dir()
    for f in logo_dir.glob("*"):
        f.unlink()
    assert get("acme.com") == ("miss",)
    net["pages"]["https://acme.com/favicon.ico"] = img(PNG, "image/svg+xml")
    for f in logo_dir.glob("*"):
        f.unlink()
    assert get("acme.com") == ("miss",)
    net["pages"]["https://acme.com/favicon.ico"] = img(b"<html>not an image</html>")
    for f in logo_dir.glob("*"):
        f.unlink()
    assert get("acme.com") == ("miss",)


def test_positive_cache_shared_and_expiry(net, monkeypatch):
    net["pages"]["https://acme.com/favicon.ico"] = img()
    assert get("acme.com")[0] == "hit"
    n = len(net["calls"])
    assert get("ACME.com")[0] == "hit" and len(net["calls"]) == n
    assert any(logo.cache_dir().glob("*.img"))
    real = time.time()
    monkeypatch.setattr(time, "time", lambda: real + 31 * 86400)
    assert get("acme.com")[0] == "hit" and len(net["calls"]) > n


def test_negative_cache(net, monkeypatch):
    assert get("nologo.com") == ("miss",)
    n = len(net["calls"])
    assert get("nologo.com") == ("miss",) and len(net["calls"]) == n
    real = time.time()
    monkeypatch.setattr(time, "time", lambda: real + 2 * 86400)
    net["pages"]["https://nologo.com/favicon.ico"] = img()
    assert get("nologo.com")[0] == "hit"


def test_endpoint(client, net):
    net["pages"]["https://acme.com/favicon.ico"] = img()
    r = client.get("/api/logo", params={"domain": "acme.com"})
    assert r.status_code == 200 and r.content == PNG and r.headers["content-type"] == "image/png"
    assert "max-age=2592000" in r.headers["cache-control"]
    r = client.get("/api/logo", params={"domain": "none.com"})
    assert r.status_code == 404 and "max-age=86400" in r.headers["cache-control"]
    assert client.get("/api/logo", params={"domain": "127.0.0.1"}).status_code == 400
    assert client.get("/api/logo").status_code == 400
    from app.main import app

    # Yerel masaüstü: başka sitelerden gelen istek reddedilir.
    assert TestClient(app).get("/api/logo", params={"domain": "acme.com"},
                               headers={"Origin": "https://evil.example"}).status_code == 403


# --- company_domain ----------------------------------------------------------------------------

def test_company_domain_from_apply_url():
    assert company_domain("Acme", "https://www.acme.com/careers/1") == "acme.com"
    assert company_domain("Acme", "http://jobs.acme.com.tr/x") == "jobs.acme.com.tr"


@pytest.mark.parametrize("url", [
    "https://www.linkedin.com/jobs/view/1", "https://tr.indeed.com/viewjob?jk=1", "https://www.kariyer.net/is-ilani/x",
    "https://boards.greenhouse.io/acme/jobs/1", "https://jobs.lever.co/acme/1", "https://jobs.ashbyhq.com/acme",
    "https://apply.workable.com/acme/j/1", "https://remoteok.com/remote-jobs/1",
    "https://weworkremotely.com/remote-jobs/x", "https://acme.myworkdayjobs.com/en/x", "", "mailto:a@acme.com",
    "https://127.0.0.1/x", "not a url",
])
def test_company_domain_job_boards_null(url):
    assert company_domain("Acme", url) is None


def test_company_domain_known_site_fallback():
    sites = {name_key("Çağrı Yazılım A.Ş."): "https://www.cagri.example"}
    assert company_domain("Çağrı Yazılım A.Ş.", "https://www.linkedin.com/jobs/1", sites) == "cagri.example"
    assert company_domain("Başka", "https://www.linkedin.com/jobs/1", sites) is None
    assert domain_from_url(None) is None


def test_job_endpoints_include_company_domain(client):
    from app.jobs.models import JobPosting

    async def seed():
        s = client.store
        await s.upsert([JobPosting(source="x", external_id="1", url="https://www.linkedin.com/jobs/view/1",
                                  title="Dev", company="Acme", apply_url="https://acme.com/jobs/1"),
                         JobPosting(source="x", external_id="2", url="https://www.linkedin.com/jobs/view/2",
                                  title="Dev2", company="Foo", apply_url="https://www.linkedin.com/jobs/view/2")])
    asyncio.run(seed())
    jobs = {j["title"]: j for j in client.get("/api/jobs/").json()["jobs"]}
    assert jobs["Dev"]["company_domain"] == "acme.com" and jobs["Dev2"]["company_domain"] is None
    assert client.get(f"/api/jobs/{jobs['Dev']['id']}").json()["company_domain"] == "acme.com"
