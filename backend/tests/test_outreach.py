"""Outreach: İK bulma, taslaklar, onay kapısı, limitli gönderici, gelen kutusu (hepsi sahte nesnelerle)."""

import asyncio
import email
import sqlite3
from contextlib import asynccontextmanager
from email import policy
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.jobs.models import JobPosting
from app.outreach import drafts, finder, inbox, routes, sender, store
from app.platform import applications as apps
from app.platform.db import set_db_path
from app.platform.settings import set_setting

FX = Path(__file__).parent / "fixtures" / "outreach"
run = asyncio.run


@pytest.fixture(autouse=True)
def _linkedin_as_server_site(request):
    """Bu dosyadaki mekanizma testleri LinkedIn'i sunucu sitesi olarak kullanır (eski düzen)."""
    if request.node.name in []:
        yield
        return
    request.getfixturevalue("server_linkedin")
    yield


def fx(name):
    return (FX / name).read_text(encoding="utf-8")


@pytest.fixture
def env(tmp_path, monkeypatch):
    set_db_path(str(tmp_path / "t.db"))
    store.init()
    apps.init()
    conn = sqlite3.connect(tmp_path / "t.db")
    conn.execute("CREATE TABLE companies (id TEXT, name TEXT, website TEXT, contact_email TEXT, "
                 "application_status TEXT, notes TEXT)")
    conn.execute("INSERT INTO companies VALUES ('tk1','ÖRNEK YAZILIM A.Ş.','https://ornekyazilim.test',"
                 "'hr@ornekyazilim.test','not_applied','')")
    conn.commit(); conn.close()
    pushes = []
    monkeypatch.setattr("app.platform.notifications.send_push", lambda t, b, u="/": pushes.append((t, b)) or 1)

    async def fake_final(text, kind, lang, context="", corpus_text=None):
        return {"text": text, "passed": True}
    monkeypatch.setattr("app.ai.grounding.finalize_text", fake_final)
    yield SimpleNamespace(tmp=tmp_path, pushes=pushes, outbox=tmp_path / "outbox")
    set_db_path(None)


def make_job(score=85, url="https://www.linkedin.com/jobs/view/1/"):
    return JobPosting(source="linkedin", external_id="1", url=url, title="Backend Developer",
                      company="Örnek Yazılım", description="Python backend", ai_eval={"score": score, "decision": "apply"})


async def fake_run_task(task, system, prompt, schema=None, **kw):
    assert task == "outreach"
    if "note" in (schema or {}).get("properties", {}):
        return {"note": "Merhaba, Backend Developer ilanınızla ilgileniyorum. Bağlanmak isterim."}
    return {"subject": "Başvuru: Backend Developer", "body": "Merhaba, CV'm ekte."}


def packet_module(tmp, with_cv=True):
    cv = tmp / "cv.pdf"
    if with_cv:
        cv.write_bytes(b"%PDF-1.4 fake")
    pk = {"id": 1, "job_id": "x", "lang": "tr", "cv_path": str(cv), "cover_letter": "Kısa mektup."}
    return SimpleNamespace(get_packet_for_job=lambda jid: pk, ensure_packet=None)


class FakeCtx:
    def __init__(self, pages): self.pages = list(pages)
    async def new_page(self): return FakePage(self.pages)


class FakePage:
    def __init__(self, pages): self.pages, self.url, self._html = pages, "", ""
    async def goto(self, url, **kw): self.url, self._html = url, self.pages.pop(0)
    async def content(self): return self._html
    async def inner_text(self, sel, timeout=0): return "profil metni"
    async def close(self): pass
    class mouse:
        @staticmethod
        async def wheel(x, y): pass


@pytest.fixture(autouse=True)
def fast_human(monkeypatch):
    async def nop(*a, **k): pass
    monkeypatch.setattr("app.automation.browser.human_pause", nop)
    monkeypatch.setattr("app.automation.browser.human_scroll", nop)


# ---- ayrıştırıcılar ----

def test_parsers():
    team = finder.parse_hiring_team(fx("linkedin_job_hiring_team.html"))
    assert [p["name"] for p in team] == ["Ayşe Örnek", "Mehmet Deneme"]
    assert team[0]["title"] == "Talent Acquisition Specialist"
    assert team[0]["profile_url"] == "https://www.linkedin.com/in/ayse-ornek-123/"
    hr = finder.parse_company_people(fx("linkedin_company_people.html"))
    assert [p["name"] for p in hr] == ["Ali Veli", "Zeynep Test", "Selin X"]
    assert finder.parse_company_link(fx("linkedin_job_hiring_team.html")) == "https://www.linkedin.com/company/ornek-yazilim/"
    assert finder.parse_site_emails(fx("site_kariyer.html")) == ["kariyer@ornekyazilim.test", "info@ornekyazilim.test"]


def test_find_contacts_no_guessing(env):
    @asynccontextmanager
    async def browser():
        yield FakeCtx([fx("linkedin_job_hiring_team.html"), fx("linkedin_company_people.html")])

    async def http(url):
        return fx("site_kariyer.html") if url.rstrip("/").endswith("kariyer") else None
    res = run(finder.find_contacts(make_job(), browser_factory=browser, http_get=http))
    kinds = {c["kind"] for c in res["contacts"]}
    assert kinds == {"teknokent_email", "hiring_team", "company_hr", "site_email"}
    emails = {c["email"] for c in res["contacts"] if c["email"]}
    assert emails == {"hr@ornekyazilim.test", "kariyer@ornekyazilim.test", "info@ornekyazilim.test"}


def test_find_contacts_login_wall_stops(env, monkeypatch):
    async def wall(page): return True
    monkeypatch.setattr("app.automation.browser.is_login_wall", wall)

    @asynccontextmanager
    async def browser():
        yield FakeCtx(["<html></html>"])
    res = run(finder.find_contacts(make_job(), browser_factory=browser, http_get=None))
    assert res["login_wall"] and "oturum" in res["notes"][0].lower()


# ---- taslaklar ----

def find_stub(contacts):
    async def f(job): return {"contacts": contacts, "notes": [], "login_wall": False, "browser_busy": False}
    return f

CONTACTS = [
    {"kind": "site_email", "email": "kariyer@ornekyazilim.test", "name": "", "title": "", "website": "ornekyazilim.test", "tk_company_id": "", "source": "site"},
    {"kind": "hiring_team", "email": "", "name": "Ayşe Örnek", "title": "Recruiter", "profile_url": "https://www.linkedin.com/in/a/", "source": "x"},
]


def test_drafts_threshold_and_creation(env, monkeypatch):
    monkeypatch.setattr(drafts, "_packets", lambda: packet_module(env.tmp))
    low = run(drafts.draft_for_job(make_job(score=50), find=find_stub(CONTACTS), run_task=fake_run_task, outbox_dir=env.outbox))
    assert low["created"] == [] and "eşiğin" in low["skipped"][0]
    res = run(drafts.draft_for_job(make_job(), find=find_stub(CONTACTS), run_task=fake_run_task, outbox_dir=env.outbox))
    assert len(res["created"]) == 2
    items = store.list_items()
    mail = next(i for i in items if i["type"] == "email")
    inv = next(i for i in items if i["type"] == "linkedin_invite")
    assert mail["status"] == "draft" and mail["attachment"].endswith("cv.pdf") and mail["to_addr"] == "kariyer@ornekyazilim.test"
    assert 0 < len(inv["body"]) <= 300
    again = run(drafts.draft_for_job(make_job(), find=find_stub(CONTACTS), run_task=fake_run_task, outbox_dir=env.outbox))
    assert again["created"] == []  # ikinci taslak açılmaz


def test_no_packet_no_mail_and_note_trim(env, monkeypatch):
    monkeypatch.setattr(drafts, "_packets", lambda: packet_module(env.tmp, with_cv=False))
    res = run(drafts.draft_for_job(make_job(), find=find_stub(CONTACTS), run_task=fake_run_task, outbox_dir=env.outbox))
    assert [i["type"] for i in store.list_items()] == ["linkedin_invite"]
    assert any("paketi yok" in s for s in res["skipped"])
    long = "Bir cümle. " * 60
    assert len(drafts.trim_note(long)) <= 300 and drafts.trim_note(long).endswith(".")


def test_outbox_history_blocks_mail(env, monkeypatch):
    from app.email.history import record_sent
    record_sent(env.outbox, {"id": "zz", "to": "kariyer@ornekyazilim.test"})
    monkeypatch.setattr(drafts, "_packets", lambda: packet_module(env.tmp))
    res = run(drafts.draft_for_job(make_job(), find=find_stub(CONTACTS), run_task=fake_run_task, outbox_dir=env.outbox))
    assert not any(i["type"] == "email" for i in store.list_items())
    assert any("daha önce" in s for s in res["skipped"])


# ---- kapı: yalnızca onaylı öğe ----

def add_mail(env, n=1, addr="ik{}@firma{}.test"):
    cv = env.tmp / "cv.pdf"; cv.write_bytes(b"%PDF")
    ids = []
    for i in range(n):
        ids.append(store.create_item({"type": "email", "company": f"Firma{i}", "company_key": f"firma{i}",
                                      "to_addr": addr.format(i, i), "subject": "Konu", "body": "Metin", "attachment": str(cv),
                                      "dedupe_key": f"email:{i}"}))
    return ids


def add_invite(n=1):
    return [store.create_item({"type": "linkedin_invite", "company": "F", "profile_url": f"https://www.linkedin.com/in/p{i}/",
                               "body": "Merhaba, bağlanalım.", "dedupe_key": f"inv:{i}"}) for i in range(n)]


class FakeSMTP:
    is_configured = True
    def __init__(self): self.sent = []
    async def send_email(self, to, subject, body, attachments=None, from_name=None):
        self.sent.append((to, subject, attachments))


class FakeDriver:
    def __init__(self, text="", note_ok=True, state="can_connect"):
        self.text, self.note_ok, self.state, self.log = text, note_ok, state, []
    async def open(self, url): self.log.append("open"); return "ok"
    async def page_text(self): return self.text
    async def profile_state(self): return self.state
    async def start_connect(self): self.log.append("connect")
    async def note_allowed(self): return self.note_ok
    async def fill_note(self, n): self.log.append("note")
    async def submit(self, with_note): self.log.append(f"submit:{with_note}")


def factory_for(driver, opened=None):
    @asynccontextmanager
    async def f():
        if opened is not None: opened.append(1)
        yield driver
    return f


def test_unapproved_cannot_send(env):
    (mid,) = add_mail(env)
    (iid,) = add_invite()
    smtp, opened = FakeSMTP(), []
    with pytest.raises(sender.NotApproved):
        run(sender.send_email_item(mid, email_service=smtp, outbox_dir=env.outbox))
    with pytest.raises(sender.NotApproved):
        run(sender.send_invite_item(iid, driver_factory=factory_for(FakeDriver(), opened)))
    assert smtp.sent == [] and opened == []
    assert run(sender.run_queue(sleep=lambda s: asyncio.sleep(0), email_service=smtp, driver_factory=factory_for(FakeDriver(), opened)))["sent"] == 0
    assert store.get(mid)["status"] == "draft" and not opened


def test_approved_email_sends_and_records(env):
    (mid,) = add_mail(env)
    store.transition(mid, "draft", "approved")
    smtp = FakeSMTP()
    item = run(sender.send_email_item(mid, email_service=smtp, outbox_dir=env.outbox))
    assert item["status"] == "sent" and smtp.sent[0][0] == "ik0@firma0.test" and smtp.sent[0][2][0][0] == b"%PDF"
    from app.email.history import blocked_reason
    assert blocked_reason(env.outbox, "outreach:firma0", "ik0@firma0.test")
    assert apps.list_applications()[0]["channel"] == "email"
    with pytest.raises(sender.NotApproved):  # ikinci kez gitmez
        run(sender.send_email_item(mid, email_service=smtp, outbox_dir=env.outbox))
    assert len(smtp.sent) == 1


def test_daily_limits_enforced_and_gaps(env):
    ids = add_mail(env, 3)
    inv = add_invite(3)
    set_setting("daily_email_limit", 2); set_setting("daily_invite_limit", 1)
    for i in ids + inv:
        store.transition(i, "draft", "approved", extra={"approved_at": store.now_iso()})
    smtp, d, sleeps = FakeSMTP(), FakeDriver(), []

    async def fake_sleep(s): sleeps.append(s)
    res = run(sender.run_queue(sleep=fake_sleep, gap=lambda: 7, email_service=smtp, driver_factory=factory_for(d), outbox_dir=env.outbox))
    assert res["sent"] == 3 and len(smtp.sent) == 2 and d.log.count("submit:True") == 1
    assert sleeps == [7, 7]
    left = [i["status"] for i in store.list_items()]
    assert left.count("approved") == 3 and left.count("sent") == 3
    with pytest.raises(sender.LimitReached):
        run(sender.send_email_item(ids[2], email_service=smtp, outbox_dir=env.outbox))
    p = sender.progress()
    assert p["limits"]["email"]["remaining"] == 0 and p["queued"] == 3


def test_linkedin_halt_pauses_and_notifies(env):
    inv = add_invite(2)
    (mid,) = add_mail(env)
    for i in inv + [mid]:
        store.transition(i, "draft", "approved", extra={"approved_at": store.now_iso()})
    d = FakeDriver(text="You've reached the weekly invitation limit")
    smtp = FakeSMTP()
    run(sender.run_queue(sleep=lambda s: asyncio.sleep(0), email_service=smtp, driver_factory=factory_for(d), outbox_dir=env.outbox))
    assert "submit:True" not in d.log and "submit:False" not in d.log
    assert store.get(inv[0])["status"] == "approved" and store.get(inv[1])["status"] == "approved"
    assert sender.linkedin_pause()["reason"] == "weekly_limit"
    assert env.pushes and "LinkedIn" in env.pushes[0][0]
    assert len(smtp.sent) == 1  # mail yine gider
    with pytest.raises(sender.LinkedInHalt):
        run(sender.send_invite_item(inv[1], driver_factory=factory_for(FakeDriver())))


def test_note_quota_exhausted(env):
    a, b = add_invite(2)
    store.update(b, {"without_note": True})
    for i in (a, b):
        store.transition(i, "draft", "approved")
    d = FakeDriver(note_ok=False)
    run(sender.send_invite_item(a, driver_factory=factory_for(d)))
    assert store.get(a)["status"] == "draft" and "not hakkı" in " ".join(store.get(a)["warnings"]).lower()
    assert "submit:True" not in d.log and "submit:False" not in d.log
    d2 = FakeDriver(note_ok=False)
    assert run(sender.send_invite_item(b, driver_factory=factory_for(d2)))["status"] == "sent"
    assert "submit:False" in d2.log


# ---- API ----

@pytest.fixture
def client(env, monkeypatch):
    monkeypatch.setattr(sender, "kick", lambda: None)
    app = FastAPI(); app.include_router(routes.router, prefix="/api")
    return TestClient(app)


def test_queue_api_flow(client, env):
    (mid,) = add_mail(env)
    (iid,) = add_invite()
    assert {r["type"] for r in client.get("/api/queue").json()} == {"email", "linkedin_invite"}
    assert [r["id"] for r in client.get("/api/queue?type=email").json()] == [mid]
    r = client.patch(f"/api/queue/{iid}", json={"body": "x" * 301})
    assert r.status_code == 400
    assert client.patch(f"/api/queue/{mid}", json={"subject": "Yeni"}).json()["subject"] == "Yeni"
    out = client.post("/api/queue/approve", json={"ids": [mid, iid, 999]}).json()
    assert out["queued"] == 2 and out["rejected"][0]["id"] == 999
    assert client.patch(f"/api/queue/{mid}", json={"subject": "Geç"}).status_code == 409
    assert client.delete(f"/api/queue/{mid}").status_code == 200  # onaylı ama gönderilmemiş silinebilir
    assert client.get("/api/queue/progress").json()["limits"]["email"]["limit"] == 10


def test_approve_rejects_blocked_address(client, env, monkeypatch):
    from app.config import settings
    from app.email.history import record_sent
    monkeypatch.setattr(settings, "DATA_DIR", str(env.tmp))
    (mid,) = add_mail(env)
    record_sent(env.tmp / "outbox", {"id": "q", "to": "ik0@firma0.test"})
    out = client.post("/api/queue/approve", json={"ids": [mid]}).json()
    assert out["queued"] == 0 and "daha önce" in out["rejected"][0]["reason"]
    assert store.get(mid)["status"] == "draft"


# ---- gelen kutusu ----

def eml(name):
    return email.message_from_string(fx(name), policy=policy.default)


def test_classify():
    ours = {"ik@ornekyazilim.test", "kariyer@ornekyazilim.test", "eski@kapaliyazilim.test"}
    assert inbox.classify(eml("reply.eml"), ours)["kind"] == "reply"
    assert inbox.classify(eml("auto_reply.eml"), ours)["kind"] == "auto_reply"
    b = inbox.classify(eml("bounce.eml"), ours)
    assert b["kind"] == "bounce" and b["address"] == "eski@kapaliyazilim.test"
    assert inbox.classify(eml("unrelated.eml"), ours)["kind"] == "other"


class FakeIMAP:
    def __init__(self, host): self.msgs = [fx(n).encode() for n in ("reply.eml", "auto_reply.eml", "bounce.eml", "unrelated.eml")]
    def login(self, a, p): assert (a, p) == ("me@example.test", "pw")
    def select(self, box, readonly=False): assert readonly; return "OK", [b""]
    def search(self, *a): return "OK", [b" ".join(str(i + 1).encode() for i in range(len(self.msgs)))]
    def fetch(self, mid, spec): assert "PEEK" in spec; return "OK", [(b"1", self.msgs[int(mid) - 1])]
    def logout(self): pass


def test_check_inbox_updates_everything(env):
    a = store.create_item({"type": "email", "company": "Örnek", "to_addr": "ik@ornekyazilim.test", "company_key": "ornek", "dedupe_key": "a"})
    b = store.create_item({"type": "email", "company": "Kapalı", "to_addr": "eski@kapaliyazilim.test", "company_key": "kapali", "dedupe_key": "b"})
    for i in (a, b):
        store.transition(i, "draft", "approved"); store.update(i, {"status": "sent", "sent_day": store.today()})
        apps.insert_records([{"company": "x", "source_ref": f"outreach:{i}", "status": "Mail gönderildi"}])
    pushed = []
    st = run(inbox.check_inbox(imap_factory=FakeIMAP, outbox=env.outbox, credentials=("me@example.test", "pw"),
                               push=lambda t, b, u="/": pushed.append(t)))
    assert st["ok"] and st["replies"] == 1 and st["bounces"] == 1 and st["auto_replies"] == 1
    assert store.get(a)["status"] == "replied" and store.get(b)["status"] == "bounced"
    assert pushed == ["Cevap geldi"]
    assert "eski@kapaliyazilim.test" in (env.outbox / "bounced.txt").read_text()
    rows = {r["source_ref"]: r["status"] for r in apps.list_applications()}
    assert rows[f"outreach:{a}"] == "Cevap geldi" and rows[f"outreach:{b}"] == "Mail geri döndü"
    st2 = run(inbox.check_inbox(imap_factory=FakeIMAP, outbox=env.outbox, credentials=("me@example.test", "pw"),
                                push=lambda t, b, u="/": pushed.append(t)))
    assert pushed == ["Cevap geldi"] and st2["replies"] == 0  # tekrar işlenmez


def test_check_inbox_without_credentials(env):
    st = run(inbox.check_inbox(imap_factory=FakeIMAP, outbox=env.outbox, credentials=("", "")))
    assert not st["ok"] and st["error"]
