"""Tanınmayan alarm e-postalarından yapay zeka ile ilan çıkarma (sahte sağlayıcı)."""

from __future__ import annotations

import asyncio
import email
from email import policy
from pathlib import Path

from app.ai.providers import registry as reg_mod
from app.ai.providers.base import ProviderNotConfigured
from app.ai.providers.fake import FakeProvider
from app.alerts import ai_extract
from app.alerts.parser import extract_job_links
from app.alerts.service import ai_jobs
from tests.test_core_ai import FakeSecrets, env  # noqa: F401  (fixtures)

FIX = Path(__file__).parent / "fixtures" / "alerts"


def _msg(name="unknown_format.eml"):
    return email.message_from_bytes((FIX / name).read_bytes(), policy=policy.default)


def _assign(reg, responder):
    reg_mod.set_provider_factory(lambda rec, secret: FakeProvider(responder, secret=secret))
    p = reg.add("anthropic", "api_key", "A", "sk-x")
    reg.set_routing({"alerts": p["id"]})


def test_parser_finds_nothing_in_fixture():
    assert extract_job_links(_msg()) == []


def test_extracts_and_drops_unverified_urls(env):
    seen = {}

    def responder(system, prompt, schema):
        seen["prompt"] = prompt
        return {"jobs": [
            {"title": "Python Developer", "company": "Orman Dijital", "location": "Ankara",
             "url": "https://example.test/p/abc?x=1&y=2"},
            {"title": "Backend Engineer", "company": "Deniz Yazilim", "location": "Istanbul",
             "url": "https://example.test/p/def"},
            {"title": "Uydurma", "company": "X", "location": "", "url": "https://example.test/p/yok"},
            {"title": "Kısaltılmış", "url": "https://example.test/p/de"},  # kesik adres
            {"title": "", "url": "https://example.test/p/def"},
        ]}

    _assign(reg_mod.get_registry(), responder)
    jobs = asyncio.run(ai_extract.extract_jobs(_msg()))
    urls = [j.url for j in jobs]
    assert "https://example.test/p/yok" not in urls
    assert urls[:2] == ["https://example.test/p/abc?x=1&y=2", "https://example.test/p/def"]
    assert jobs[0].company == "Orman Dijital" and jobs[0].source == "linkedin"
    assert "gmail-alarm" in jobs[0].tags and jobs[0].external_id.startswith("ai-")
    assert "Python Developer" in seen["prompt"]


def test_silent_when_no_provider(env):
    assert asyncio.run(ai_extract.extract_jobs(_msg())) == []
    assert asyncio.run(ai_jobs([_msg()], set())) == []


def test_provider_error_skips(env):
    def boom(s, p, sc):
        raise RuntimeError("kötü")

    _assign(reg_mod.get_registry(), boom)
    assert asyncio.run(ai_extract.extract_jobs(_msg())) == []


def test_ai_jobs_dedupes_known(env):
    _assign(reg_mod.get_registry(), lambda s, p, sc: {"jobs": [
        {"title": "Backend Engineer", "url": "https://example.test/p/def"}]})
    assert asyncio.run(ai_jobs([_msg()], {"https://example.test/p/def"})) == []
    assert len(asyncio.run(ai_jobs([_msg()], set()))) == 1


def test_reader_collects_unparsed(monkeypatch):
    from app.alerts import reader

    raw = (FIX / "unknown_format.eml").read_bytes()

    class IMAP:
        def __init__(self, host): pass
        def login(self, *a): pass
        def select(self, *a, **k): pass
        def search(self, *a): return "OK", [b"1"]
        def fetch(self, mid, spec): return "OK", [(b"1", raw)]
        def logout(self): pass

    out: list = []
    assert reader.read_alert_links("a@x.test", "pw", imap_factory=IMAP, unparsed=out) == []
    assert len(out) == 1


def test_url_boundary():
    from app.alerts.ai_extract import url_in_text

    h = 'a <a href="https://x.test/p/abc?x=1&y=2">t</a> https://x.test/p/long) son https://x.test/p/end'
    assert url_in_text("https://x.test/p/abc?x=1&y=2", h)
    assert url_in_text("https://x.test/p/long", h)       # ardından )
    assert url_in_text("https://x.test/p/end", h)        # metin sonu
    assert not url_in_text("https://x.test/p/ab", h)     # kesik
    assert not url_in_text("https://x.test/p/abc?x=1", h)
    assert not url_in_text("https://x.test/p/lon", h)


def test_truncated_url_dropped(env):
    _assign(reg_mod.get_registry(), lambda s, p, sc: {"jobs": [
        {"title": "A", "url": "https://example.test/p/de"},
        {"title": "B", "url": "https://example.test/p/abc?x=1"},
        {"title": "C", "url": "https://example.test/p/def"}]})
    jobs = asyncio.run(ai_extract.extract_jobs(_msg()))
    assert [j.url for j in jobs] == ["https://example.test/p/def"]
