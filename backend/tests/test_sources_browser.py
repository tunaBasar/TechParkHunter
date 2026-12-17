"""Toplayıcı ayrıştırıcıları, tarayıcı yardımcıları, kaynak ayarları. Ağsız çalışır."""

import asyncio
import email
import sqlite3
import time
from email import policy
from pathlib import Path

import pytest

from app.alerts import parser as alert_parser
from app.alerts import reader as alert_reader
from app.alerts import service as alert_service
from app.automation import browser
from app.jobs import sources
from app.jobs.collectors import NeedsLogin, indeed, jobgether, kariyernet, linkedin, youthall
from app.jobs.collectors.common import SourceBlocked, block_reason, queries_and_locations
from app.jobs.models import ApplyType

FX = Path(__file__).parent / "fixtures"


def fx(name: str) -> str:
    return (FX / "jobs" / name).read_text(encoding="utf-8")


def eml(name: str):
    return email.message_from_bytes((FX / "alerts" / name).read_bytes(), policy=policy.default)


# --- ayrıştırıcılar (gerçek herkese açık sayfalardan kaydedilmiş fixture'lar) ---

def test_linkedin_listing_and_detail():
    jobs = linkedin.parse_listing(fx("linkedin_search.html"))
    assert len(jobs) == 6 and len({j.external_id for j in jobs}) == 6
    first = jobs[0]
    assert (first.title, first.company, first.external_id) == ("Senior Backend Developer", "Jotform", "4122793734")
    assert first.url == "https://www.linkedin.com/jobs/view/4122793734/"
    assert first.posted_at == "2026-12-02" and "Ankara" in first.location
    detail = linkedin.parse_detail(fx("linkedin_detail.html"), first)
    assert len(detail.description) > 500 and "Jotform" in detail.description
    assert detail.apply_type == ApplyType.UNKNOWN  # misafir görünümünde belirsiz
    assert len(detail.tags) == len(set(detail.tags))


def test_linkedin_apply_type_logged_in_markup():
    job = linkedin.parse_listing(fx("linkedin_search.html"))[0]
    easy = '<html><body><button class="jobs-apply-button" aria-label="Easy Apply to X">Kolay Başvuru</button></body></html>'
    ext = '<html><body><a class="jobs-apply-button" href="https://ats.example.test/apply/9">Başvur</a></body></html>'
    assert linkedin.parse_detail(easy, job).apply_type == ApplyType.EASY_APPLY
    d = linkedin.parse_detail(ext, job)
    assert d.apply_type == ApplyType.EXTERNAL and d.apply_url == "https://ats.example.test/apply/9"
    off = '<a data-tracking-control-name="public_jobs_apply-link-offsite_sign-up" href="https://x.test/a">Başvur</a>'
    assert linkedin.parse_detail(off, job).apply_url == "https://x.test/a"


def test_linkedin_url_builder_uses_source_settings():
    url = linkedin.build_url({"remote_only": True}, "data engineer", "İzmir", 2)
    assert "keywords=data+engineer" in url and "start=50" in url and "f_WT=2" in url


def test_youthall_listing_and_detail():
    jobs = youthall.parse_listing(fx("youthall_list.html"))
    assert len(jobs) == 6
    assert jobs[0].company == "Commencis" and jobs[0].location == "İstanbul"
    assert not jobs[0].external_id.startswith(("en/", "tr/"))
    d = youthall.parse_detail(fx("youthall_detail.html"), jobs[0])
    assert d.apply_type == ApplyType.EASY_APPLY and d.apply_url.endswith("/apply/")
    assert len(d.description) > 200 and any("son başvuru" in t for t in d.tags)


def test_jobgether_listing_and_detail():
    jobs = jobgether.parse_listing(fx("jobgether_list.html"))
    assert len(jobs) == 6 and all(j.remote for j in jobs)
    assert jobs[0].company == "Akamai Technologies" and jobs[0].location.startswith("Remote")
    assert jobs[0].salary.startswith("$")
    d = jobgether.parse_detail(fx("jobgether_detail.html"), jobs[0])
    assert d.apply_type == ApplyType.EXTERNAL and d.apply_url.startswith("https://") \
        and "jobgether.com" not in d.apply_url
    assert len(d.description) > 200


def test_indeed_listing_and_detail():
    jobs = indeed.parse_listing(fx("indeed_search.html"))
    assert [j.external_id for j in jobs] == ["a1b2c3d4e5f60001", "a1b2c3d4e5f60002"]
    assert jobs[0].salary.startswith("₺") and jobs[0].apply_type == ApplyType.EASY_APPLY
    easy = indeed.parse_detail(fx("indeed_detail_easy.html"), jobs[0])
    assert easy.apply_type == ApplyType.EASY_APPLY and "Spring Boot" in easy.description
    ext = indeed.parse_detail(fx("indeed_detail_external.html"), jobs[1])
    assert ext.apply_type == ApplyType.EXTERNAL and ext.apply_url == "https://kariyer.ornek-sirket.test/ilan/42"


def test_kariyernet_listing_and_detail():
    jobs = kariyernet.parse_listing(fx("kariyernet_search.html"))
    assert [j.external_id for j in jobs] == ["1234567", "7654321"]
    assert jobs[0].company == "Örnek Yazılım A.Ş." and jobs[1].title == "Yazılım Uzmanı"
    assert "?" not in jobs[1].url
    d = kariyernet.parse_detail(fx("kariyernet_detail.html"), jobs[0])
    assert d.apply_type == ApplyType.EXTERNAL and d.apply_url.startswith("https://kariyer.ornek")
    assert "Spring" in d.description and d.posted_at == "2026-12-05"


def test_parsers_tolerate_garbage():
    for mod in (linkedin, indeed, kariyernet, youthall, jobgether):
        assert mod.parse_listing("<html><body>boş</body></html>") == []
        assert mod.parse_listing("") == []


def test_block_and_login_wall_detection():
    assert block_reason("<title>Access to this page has been denied</title>")
    assert block_reason("<title>Blocked - Indeed.com</title>")
    assert block_reason("<html><body>normal sayfa</body></html>") is None
    assert browser.looks_like_login_wall("https://www.linkedin.com/authwall?x=1")
    assert browser.looks_like_login_wall("https://x.test/a", "Join to view this job")
    assert not browser.looks_like_login_wall("https://www.linkedin.com/jobs/search/", "x" * 6000)


def test_queries_come_from_source_settings():
    assert queries_and_locations({"queries": []}) == []
    pairs = queries_and_locations({"queries": ["a", "b"], "locations": ["X", "Y"], "max_queries": 3})
    assert pairs == [("a", "X"), ("a", "Y"), ("b", "X")]
    assert queries_and_locations({"queries": ["a"], "location": "Z"}) == [("a", "Z")]


# --- oturum durumu ve kilit ---

def _cookie_db(profile: Path, names, expires):
    d = profile / "Default" / "Network"
    d.mkdir(parents=True)
    con = sqlite3.connect(d / "Cookies")
    con.execute("CREATE TABLE cookies (host_key TEXT, name TEXT, expires_utc INTEGER, value TEXT)")
    for n in names:
        con.execute("INSERT INTO cookies VALUES (?,?,?,?)", (".linkedin.com", n, expires, "x"))
    con.commit()
    con.close()


def test_session_state_reads_cookie_names(tmp_path):
    assert browser.session_state("linkedin", tmp_path / "yok") == "logged_out"
    future = int((time.time() + 11644473600 + 86400) * 1_000_000)
    _cookie_db(tmp_path / "p1", ["li_at"], future)
    assert browser.session_state("linkedin", tmp_path / "p1") == "logged_in"
    _cookie_db(tmp_path / "p2", ["li_at"], 1)  # süresi dolmuş
    assert browser.session_state("linkedin", tmp_path / "p2") == "logged_out"
    _cookie_db(tmp_path / "p3", ["baska"], future)
    assert browser.session_state("linkedin", tmp_path / "p3") == "logged_out"
    assert browser.session_state("kariyernet", tmp_path / "p1") == "unknown"


def test_headless_and_channel_resolution(monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    assert browser.resolve_headless(None) is True
    monkeypatch.setenv("DISPLAY", ":99")
    assert browser.resolve_headless(None) is False
    assert browser.resolve_headless(True) is True
    monkeypatch.setattr(browser.platform, "machine", lambda: "aarch64")
    assert browser.resolve_channel() is None
    monkeypatch.setattr(browser.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(browser.shutil, "which", lambda n: "/usr/bin/google-chrome" if n == "google-chrome" else None)
    assert browser.resolve_channel() == "chrome"
    monkeypatch.setattr(browser.shutil, "which", lambda n: None)
    assert browser.resolve_channel() is None


def test_file_lock_allows_single_user(tmp_path):
    async def run():
        lock = tmp_path / "profile.lock"
        fd = await browser._acquire_file_lock(lock, 1)
        with pytest.raises(browser.BrowserBusy):
            await browser._acquire_file_lock(lock, 0.6)
        import os
        browser._unlock(fd)
        os.close(fd)
        fd2 = await browser._acquire_file_lock(lock, 1)
        os.close(fd2)
    asyncio.run(run())


# --- kaynak akışı: giriş yoksa tarayıcı hiç açılmaz ---

def test_collector_returns_needs_login_without_opening_browser(tmp_path, monkeypatch):
    monkeypatch.setattr("app.jobs.collectors.common.session_state", lambda site: "logged_out")

    def boom(*a, **k):
        raise AssertionError("tarayıcı açılmamalıydı")
    monkeypatch.setattr("app.jobs.collectors.common.browser_session", boom)
    jobs, report = asyncio.run(sources.collect_all(str(tmp_path), only=["indeed"]))
    assert jobs == []
    assert report.per_source["indeed"]["status"] == "needs_login"
    assert sources.load_state(str(tmp_path))["indeed"]["status"] == "needs_login"


def test_blocked_source_status(tmp_path, monkeypatch):
    async def blocked(src, cfg):
        raise SourceBlocked("captcha")
    monkeypatch.setitem(sources.COLLECTORS, "indeed", blocked)
    _, report = asyncio.run(sources.collect_all(str(tmp_path), only=["indeed"]))
    assert report.per_source["indeed"]["status"] == "blocked"


def test_sources_listing_and_update(tmp_path):
    data = str(tmp_path)
    listing = sources.describe_sources(data)
    by_id = {s["id"]: s for s in listing["sources"]}
    assert by_id["remoteok"]["session"] == "not_required"
    assert by_id["indeed"]["needs_browser"] and by_id["indeed"]["session"] in ("logged_in", "logged_out")
    assert by_id["linkedin"]["session"] == "phone_only" and by_id["linkedin"]["enabled"] is False
    assert "gmail_alerts" in by_id
    assert not any("secretcv" in (s["id"] + s["type"]).lower() for s in listing["sources"])
    upd = sources.update_source(data, "linkedin", {"enabled": True, "queries": ["  data  ", ""], "locations": ["Ankara"]})
    assert upd["enabled"] is True and upd["queries"] == ["data"]
    assert next(x for x in sources.load_sources(data)["sources"] if x["id"] == "linkedin")["locations"] == ["Ankara"]
    with pytest.raises(ValueError):
        sources.update_source(data, "linkedin", {"type": "x"})
    with pytest.raises(ValueError):
        sources.update_source(data, "linkedin", {"max_pages": 0})
    with pytest.raises(ValueError):
        sources.update_source(data, "linkedin", {"enabled": "evet"})
    with pytest.raises(KeyError):
        sources.update_source(data, "yok", {"enabled": True})


# --- Gmail alarm okuyucu (sentetik .eml, sahte IMAP) ---

def test_alert_link_extraction():
    li = alert_parser.extract_job_links(eml("linkedin_alert.eml"))
    assert [l.external_id for l in li] == ["4122793734", "4403441210"]
    assert li[0].url == "https://www.linkedin.com/jobs/view/4122793734/" and li[0].title == "Senior Backend Developer"
    ind = alert_parser.extract_job_links(eml("indeed_alert.eml"))
    assert [l.external_id for l in ind] == ["a1b2c3d4e5f60001", "a1b2c3d4e5f60002"]
    kn = alert_parser.extract_job_links(eml("kariyernet_alert.eml"))
    assert [l.external_id for l in kn] == ["1234567", "7654321"]
    assert alert_parser.extract_job_links(eml("other_sender.eml")) == []


class FakeIMAP:
    instances: list = []

    def __init__(self, host):
        self.host, self.calls, self.readonly = host, [], None
        FakeIMAP.instances.append(self)
        self.msgs = {b"1": (FX / "alerts" / "linkedin_alert.eml").read_bytes(),
                     b"2": (FX / "alerts" / "indeed_alert.eml").read_bytes()}

    def login(self, u, p):
        self.calls.append(("login", u))

    def select(self, box, readonly=False):
        self.readonly = readonly
        return "OK", [b"2"]

    def search(self, charset, *criteria):
        self.calls.append(("search", criteria))
        return "OK", [b"1 2"] if criteria[1] == "linkedin.com" or criteria[1] == "indeed.com" else [b""]

    def fetch(self, mid, spec):
        self.calls.append(("fetch", spec))
        return "OK", [(b"hdr", self.msgs[mid])]

    def logout(self):
        self.calls.append(("logout",))


def test_gmail_reader_is_read_only_and_dedupes():
    FakeIMAP.instances.clear()
    links = alert_reader.read_alert_links("a@example.test", "pw", imap_factory=FakeIMAP)
    imap = FakeIMAP.instances[0]
    assert imap.readonly is True
    assert all(c[1] == "(BODY.PEEK[])" for c in imap.calls if c[0] == "fetch")
    assert {l.external_id for l in links} >= {"4122793734", "a1b2c3d4e5f60001"}
    assert len(links) == len({(l.site, l.external_id) for l in links})
    assert imap.calls[-1] == ("logout",)


def test_gmail_reader_requires_credentials():
    with pytest.raises(alert_reader.AlertMailboxError):
        alert_reader.read_alert_links("", "", imap_factory=FakeIMAP)


def test_gmail_credentials_prefer_secret_store(monkeypatch):
    class Store:
        def get(self, name):
            return {"gmail_address": "s@example.test", "gmail_app_password": "sp"}.get(name)
    assert alert_reader.gmail_credentials(Store()) == ("s@example.test", "sp")

    class Empty:
        def get(self, name):
            return None
    monkeypatch.setattr(alert_reader.settings, "GMAIL_ADDRESS", "e@example.test")
    monkeypatch.setattr(alert_reader.settings, "GMAIL_APP_PASSWORD", "ep")
    assert alert_reader.gmail_credentials(Empty()) == ("e@example.test", "ep")


def test_fetch_alert_jobs_uses_page_getter():
    links = alert_parser.extract_job_links(eml("kariyernet_alert.eml"))

    async def getter(url):
        return fx("kariyernet_detail.html")
    jobs = asyncio.run(alert_service.fetch_alert_jobs(links, page_getter=getter))
    assert len(jobs) == 2 and jobs[0].source == "kariyernet" and "gmail-alarm" in jobs[0].tags
    assert "Spring" in jobs[0].description


def test_email_service_uses_app_secret_over_env(monkeypatch):
    """Uygulamaya girilen yeni Gmail şifresi .env'deki eski şifreden önce gelir (gönderim de okuma da)."""
    from app.api import deps

    monkeypatch.setattr(alert_reader.settings, "GMAIL_ADDRESS", "deniz@example.com")
    monkeypatch.setattr(alert_reader.settings, "GMAIL_APP_PASSWORD", "eskisifre")
    monkeypatch.setattr(deps.get_settings(), "GMAIL_ADDRESS", "deniz@example.com", raising=False)
    monkeypatch.setattr(deps.get_settings(), "GMAIL_APP_PASSWORD", "eskisifre", raising=False)
    monkeypatch.setattr(alert_reader, "gmail_credentials", lambda *a, **k: ("deniz@example.com", "yenisifre"))
    svc = deps.get_email_service()
    assert svc.settings.GMAIL_APP_PASSWORD == "yenisifre" and svc.is_configured

    from app.outreach import sender
    assert sender._email_service().settings.GMAIL_APP_PASSWORD == "yenisifre"
