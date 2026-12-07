"""İş alarmı kayıtları ve sitede kurulum akışı (sahte sayfa, ağsız)."""

import asyncio
import inspect
from contextlib import asynccontextmanager

import pytest

from app.alerts import setup as alert_setup
from app.alerts.store import AlertStore
from app.jobs.collectors import NeedsLogin
from app.scraping import engine


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def store(tmp_path):
    s = AlertStore(str(tmp_path / "t.db"))
    run(s.init())
    return s


class FakeLocator:
    def __init__(self, page, sel):
        self.page, self.sel = page, sel

    @property
    def first(self):
        return self

    async def count(self):
        return 1 if self.sel in self.page.elements or self.sel in self.page.clicked_ok else 0

    async def is_visible(self):
        return self.sel in self.page.elements

    async def inner_text(self):
        return self.page.elements.get(self.sel, "")

    async def evaluate(self, js):
        return True

    async def get_attribute(self, name):
        return ""

    async def click(self):
        self.page.clicked.append(self.sel)
        self.page.body += " " + self.page.on_click_text
        if self.page.success_sel:
            self.page.clicked_ok.add(self.page.success_sel)


class FakePage:
    def __init__(self, elements, url="https://www.linkedin.com/jobs/search/", body="", on_click_text="",
                 success_sel=None):
        self.elements, self.url, self.body = elements, url, body
        self.on_click_text, self.success_sel = on_click_text, success_sel
        self.clicked, self.clicked_ok, self.visited = [], set(), []

    async def goto(self, url, **kw):
        self.visited.append(url)

    def locator(self, sel):
        return FakeLocator(self, sel)

    async def inner_text(self, sel, timeout=0):
        return self.body


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    async def nop(*a, **k):
        return None
    monkeypatch.setattr(alert_setup, "human_pause", nop)


ALERT = {"site": "linkedin", "query": "backend developer", "location": "Ankara"}


def test_proposals_dedupe_and_status_flow(store):
    a = run(store.propose("linkedin", "backend", "Ankara", "öneri"))
    assert a and run(store.propose("linkedin", "backend", "Ankara")) is None
    assert run(store.list("proposed"))[0]["status"] == "proposed"
    out = run(alert_setup.reject_alert(store, a))
    assert out["status"] == "rejected"


def test_approve_does_not_touch_site_when_flag_off(store, monkeypatch):
    monkeypatch.setattr(alert_setup.settings, "ALERTS_LIVE_SETUP", False)
    aid = run(store.propose("linkedin", "backend", "Ankara"))

    def boom():
        raise AssertionError("tarayıcı açılmamalıydı")
    out = run(alert_setup.approve_alert(store, aid, session_factory=boom))
    assert out["status"] == "approved" and "kapalı" in out["last_error"]


def test_approve_activates_with_fake_session(store, monkeypatch):
    monkeypatch.setattr(alert_setup.settings, "ALERTS_LIVE_SETUP", True)
    page = FakePage({"button.jobs-search-create-alert__toggle": "Alert"},
                    on_click_text="Alert created", body="")

    class Ctx:
        async def new_page(self):
            return page

    @asynccontextmanager
    async def factory():
        yield Ctx()
    aid = run(store.propose("linkedin", "backend developer", "Ankara"))
    out = run(alert_setup.approve_alert(store, aid, session_factory=factory))
    assert out["status"] == "active"
    assert page.clicked == ["button.jobs-search-create-alert__toggle"]
    assert "keywords=backend+developer" in page.visited[0]
    with pytest.raises(ValueError):
        run(alert_setup.reject_alert(store, aid))


def test_login_wall_gives_needs_login_and_stays_approved(store, monkeypatch):
    monkeypatch.setattr(alert_setup.settings, "ALERTS_LIVE_SETUP", True)
    page = FakePage({}, url="https://www.linkedin.com/authwall?x=1")

    class Ctx:
        async def new_page(self):
            return page

    @asynccontextmanager
    async def factory():
        yield Ctx()

    async def wall(p):
        return True
    monkeypatch.setattr(alert_setup, "is_login_wall", wall)
    aid = run(store.propose("linkedin", "x", ""))
    out = run(alert_setup.approve_alert(store, aid, session_factory=factory))
    assert out["status"] == "approved" and out["last_error"].startswith("needs_login")


def test_recipe_never_clicks_apply_like_buttons(monkeypatch):
    async def nowall(p):
        return False
    monkeypatch.setattr(alert_setup, "is_login_wall", nowall)
    page = FakePage({"button[aria-label*='alert' i]": "Başvur ve uyarı"}, body="")
    with pytest.raises(alert_setup.AlertSetupFailed):
        run(alert_setup.apply_recipe(page, "linkedin", ALERT))
    assert page.clicked == []


def test_recipe_fails_when_not_verified(monkeypatch):
    async def nowall(p):
        return False
    monkeypatch.setattr(alert_setup, "is_login_wall", nowall)
    page = FakePage({"button.jobs-search-create-alert__toggle": "Alert"}, body="hiçbir şey")
    with pytest.raises(alert_setup.AlertSetupFailed):
        run(alert_setup.apply_recipe(page, "linkedin", ALERT))


def test_propose_from_sources(store, tmp_path):
    from app.jobs import sources
    sources.update_source(str(tmp_path), "linkedin", {"enabled": True, "queries": ["a", "b"], "locations": ["X"]})
    created = run(alert_setup.propose_from_sources(store, str(tmp_path)))
    assert len(created) == 2
    assert run(alert_setup.propose_from_sources(store, str(tmp_path))) == []


def test_relevance_prefilter_removed_from_engine():
    src = inspect.getsource(engine)
    assert "is_relevant_company" not in src
