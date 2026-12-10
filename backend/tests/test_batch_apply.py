"""Toplu başvuru (WORKER_RULES "Toplu başvuru"): öneri süzgeci, tek açık parti, eşzamanlılık sınırı,
geçiş tablosu, kullanıcı yalıtımı, observed -> submitted, batch_auto_submit ayarı, fill-context.

Gerçek yapay zeka yok: `packets.start_packet` sahtesiyle değiştirilir. Kişiler sahte (Deniz Yılmaz).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.apply import batches as bt
from app.apply import packets as pk
from app.jobs.models import ApplyType, JobPosting, JobStatus
from app.platform import db as platform_db
from app.platform import tenancy
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401


def _job(ext: str, company: str, score: int = 80, decision: str = "apply",
         apply_url: str | None = None, **kw) -> JobPosting:
    return JobPosting(source="teknokent", external_id=ext, url=f"https://ilan.example/{ext}",
                      title=f"Backend Developer {ext}", company=company,
                      apply_url=f"https://kariyer.alfa.example/{ext}" if apply_url is None else apply_url,
                      ai_eval={"decision": decision, "score": score, "reason": "Python ve FastAPI uyumlu"}, **kw)


def _seed(uid: int, jobs: list[JobPosting]) -> list[str]:
    async def go():
        st = pk.job_store()
        await st.init()
        await st.upsert(jobs)

    with tenancy.use_user(uid):
        asyncio.run(go())
    return [j.id for j in jobs]


@pytest.fixture
def ab(app_client, monkeypatch):
    calls: list[str] = []

    async def fake_start(job_id, *, force=False, include_cover_letter=True):
        calls.append(job_id)
        return {"id": f"p{len(calls)}", "status": "ready"}

    monkeypatch.setattr(pk, "start_packet", fake_start)
    c = app_client
    a, b = _two_users(c)
    return c, a["user"]["id"], b["user"]["id"], _h(a["token"]), _h(b["token"])


# --- öneri süzgeci -----------------------------------------------------------------------------

def test_suggested_filter(ab):
    c, ua, ub, ha, hb = ab
    from app.platform.applications import insert_records

    good, same_co, prev_co, applied, no_url, maybe, login = _seed(ua, [
        _job("g1", "Alfa Yazilim", score=90),
        _job("g2", "Alfa Yazilim Ltd", score=70),
        _job("p1", "Beta Bilgi", score=85),
        _job("a1", "Gama", score=95, status=JobStatus.APPLIED),
        _job("n1", "Delta", score=88, apply_url=""),
        _job("m1", "Epsilon", score=99, decision="maybe"),
        _job("k1", "Zeta", score=60, apply_url="https://www.kariyer.net/is-ilani/zeta-1",
             apply_type=ApplyType.EASY_APPLY),
    ])
    with tenancy.use_user(ua):
        insert_records([{"company": "Beta Bilgi", "position": "Backend", "channel": "form",
                         "applied_at": "2026-11-01", "status": "başvuruldu"}])
    r = c.get("/api/apply/batch/suggested", headers=ha)
    assert r.status_code == 200, r.text
    d = r.json()
    assert [i["job_id"] for i in d["items"]] == [good]
    it = d["items"][0]
    assert it["score"] == 90 and it["company"] == "Alfa Yazilim" and it["apply_url"].startswith("https://")
    assert it["site"] == "kariyer.alfa.example" and it["reason"] == "Python ve FastAPI uyumlu"
    skipped = {s["job_id"]: s["reason"] for s in d["skipped"]}
    assert skipped[same_co] == bt.R_SAME_BATCH
    assert skipped[prev_co] == bt.R_COMPANY
    assert skipped[no_url] == bt.R_NO_URL
    assert skipped[login] == bt.R_LOGIN
    assert applied not in skipped and maybe not in skipped  # başvurulmuş / karar apply değil: listede yok


def test_suggested_max_20_and_score_order(ab):
    c, ua, ub, ha, hb = ab
    _seed(ua, [_job(f"s{i}", f"Firma {i}", score=50 + i) for i in range(25)])
    items = c.get("/api/apply/batch/suggested", headers=ha).json()["items"]
    assert len(items) == bt.MAX_SUGGESTED
    scores = [i["score"] for i in items]
    assert scores == sorted(scores, reverse=True) and scores[0] == 74


# --- parti: oluşturma, 409, geçişler -----------------------------------------------------------

def test_create_batch_single_open_409(ab):
    c, ua, ub, ha, hb = ab
    j1, j2, j3 = _seed(ua, [_job("b1", "Alfa"), _job("b2", "Beta"), _job("b3", "Alfa A.S.")])
    r = c.post("/api/apply/batches", headers=ha, json={"job_ids": [j1, j2, j3]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] in ("running", "done") and d["auto_submit"] is False
    states = {i["job_id"]: i for i in d["items"]}
    assert states[j3]["state"] == "skipped" and states[j3]["reason"] == bt.R_SAME_BATCH
    r2 = c.post("/api/apply/batches", headers=ha, json={"job_ids": [j2]})
    assert r2.status_code == 409
    cur = c.get("/api/apply/batches/current", headers=ha).json()
    assert cur["id"] == d["id"]
    assert set(cur["items"][0]) >= {"job_id", "title", "company", "state", "reason", "packet_status", "updated_at"}
    with tenancy.use_user(ua):  # onay kaydı: kim, ne zaman, hangi ilanlar
        from app.platform.db import connect

        with connect() as conn:
            row = conn.execute("SELECT approved_by, approved_job_ids, created_at FROM apply_batches").fetchone()
    assert row["approved_by"] == str(ua) and j1 in row["approved_job_ids"] and row["created_at"]
    # iptal sonrası yeni parti açılabilir
    assert c.post(f"/api/apply/batches/{d['id']}/cancel", headers=ha).json()["status"] == "cancelled"
    assert c.post(f"/api/apply/batches/{d['id']}/cancel", headers=ha).status_code == 409
    assert c.post("/api/apply/batches", headers=ha, json={"job_ids": [j2]}).status_code == 200


def test_create_batch_without_eligible_400(ab):
    c, ua, ub, ha, hb = ab
    (j,) = _seed(ua, [_job("x1", "Delta", apply_url="")])
    r = c.post("/api/apply/batches", headers=ha, json={"job_ids": [j]})
    assert r.status_code == 400
    assert c.get("/api/apply/batches/current", headers=ha).json() is None


def test_invalid_transition_400(ab):
    c, ua, ub, ha, hb = ab
    j1, j2 = _seed(ua, [_job("t1", "Alfa"), _job("t2", "Beta")])
    bid = c.post("/api/apply/batches", headers=ha, json={"job_ids": [j1, j2]}).json()["id"]
    url = f"/api/apply/batches/{bid}/items/{j1}"
    assert c.post(url, headers=ha, json={"state": "submitted"}).status_code == 400  # yalnız observed ile
    assert c.post(url, headers=ha, json={"state": "uçtu"}).status_code == 400
    assert c.post(url, headers=ha, json={"state": "skipped", "reason": "Kullanıcı atladı"}).status_code == 200
    r = c.post(url, headers=ha, json={"state": "filling"})  # skipped -> filling yok
    assert r.status_code == 400 and "Geçersiz geçiş" in r.json()["detail"]
    assert c.post(f"/api/apply/batches/{bid}/items/yok", headers=ha, json={"state": "filling"}).status_code == 404


def test_transition_table_consistent():
    assert set(bt.TRANSITIONS) == set(bt.ITEM_STATES)
    for s in bt.TERMINAL - {"failed"}:
        assert bt.TRANSITIONS[s] == frozenset()
    for targets in bt.TRANSITIONS.values():
        assert targets <= set(bt.ITEM_STATES)
    assert bt.PHONE_STATES <= set(bt.ITEM_STATES) and "submitted" not in bt.PHONE_STATES


# --- yalıtım -----------------------------------------------------------------------------------

def test_two_user_isolation(ab):
    c, ua, ub, ha, hb = ab
    (ja,) = _seed(ua, [_job("i1", "Alfa")])
    (jb,) = _seed(ub, [_job("i2", "Beta")])
    bid = c.post("/api/apply/batches", headers=ha, json={"job_ids": [ja]}).json()["id"]
    assert c.get("/api/apply/batches/current", headers=hb).json() is None
    assert c.post(f"/api/apply/batches/{bid}/items/{ja}", headers=hb, json={"state": "filling"}).status_code == 404
    assert c.post(f"/api/apply/batches/{bid}/cancel", headers=hb).status_code == 404
    assert [i["job_id"] for i in c.get("/api/apply/batch/suggested", headers=hb).json()["items"]] == [jb]
    assert c.post("/api/apply/batches", headers=hb, json={"job_ids": [ja]}).status_code == 400  # A'nın ilanı B'de yok
    assert c.post("/api/apply/batches", headers=hb, json={"job_ids": [jb]}).status_code == 200  # A'nınki 409 yapmaz
    assert c.get(f"/api/jobs/{ja}/fill-context", headers=ha).json()["batch"]["id"] == bid
    assert c.get("/api/apply/batches/current", headers=ha).json()["id"] == bid


# --- observed -> submitted, fill-context ---------------------------------------------------------

def test_observed_marks_submitted_and_fill_context(ab):
    c, ua, ub, ha, hb = ab
    j1, j2 = _seed(ua, [_job("o1", "Alfa"), _job("o2", "Beta")])
    bid = c.post("/api/apply/batches", headers=ha, json={"job_ids": [j1, j2]}).json()["id"]
    fc = c.get(f"/api/jobs/{j1}/fill-context", headers=ha).json()["batch"]
    assert fc["id"] == bid and fc["auto_submit"] is False
    fc2 = c.get(f"/api/jobs/{j2}/fill-context", headers=ha).json()["batch"]
    assert isinstance(fc["token"], str) and len(fc["token"]) >= 16 and fc["token"] != fc2["token"]
    cur0 = c.get("/api/apply/batches/current", headers=ha).json()
    assert all("token" not in i for i in cur0["items"]) and fc["token"] not in str(cur0)
    with tenancy.use_user(ua):
        assert bt._item(bid, j1)["token"] == fc["token"]
    assert datetime.fromisoformat(fc["expires_at"]) - datetime.fromisoformat(fc["approved_at"]) == timedelta(hours=24)
    r = c.post("/api/applications/observed", headers=ha,
               json={"job_id": j1, "evidence": "submit_click", "via": "in_app"})
    assert r.status_code == 200, r.text
    cur = c.get("/api/apply/batches/current", headers=ha).json()
    st = {i["job_id"]: i["state"] for i in cur["items"]}
    assert st[j1] == "submitted" and cur["status"] == "running"
    assert c.get(f"/api/jobs/{j1}/fill-context", headers=ha).json()["batch"] is None  # bitti: izin yok
    with tenancy.use_user(ua):
        assert bt._item(bid, j1)["token"] == ""  # tek kullanımlık token geçersiz
    c.post(f"/api/apply/batches/{bid}/items/{j2}", headers=ha, json={"state": "skipped"})
    assert c.get("/api/apply/batches/current", headers=ha).json()["status"] == "done"
    assert c.get(f"/api/jobs/{j2}/fill-context", headers=ha).json()["batch"] is None


def test_fill_context_expired_approval(ab):
    c, ua, ub, ha, hb = ab
    (j,) = _seed(ua, [_job("e1", "Alfa")])
    bid = c.post("/api/apply/batches", headers=ha, json={"job_ids": [j]}).json()["id"]
    old = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    with tenancy.use_user(ua):
        from app.platform.db import connect

        with connect() as conn:
            conn.execute("UPDATE apply_batches SET created_at=? WHERE id=?", (old, bid))
    assert c.get(f"/api/jobs/{j}/fill-context", headers=ha).json()["batch"] is None


# --- ayar ----------------------------------------------------------------------------------------

def test_batch_auto_submit_setting(ab):
    c, ua, ub, ha, hb = ab
    assert c.get("/api/settings", headers=ha).json()["batch_auto_submit"] is False
    assert c.put("/api/settings", headers=ha, json={"batch_auto_submit": "evet"}).status_code == 400
    assert c.put("/api/settings", headers=ha, json={"batch_auto_submit": 1}).status_code == 400
    r = c.put("/api/settings", headers=ha, json={"batch_auto_submit": True})
    assert r.status_code == 200 and r.json()["batch_auto_submit"] is True
    assert c.get("/api/settings", headers=hb).json()["batch_auto_submit"] is False  # kullanıcı başına
    (j,) = _seed(ua, [_job("s1", "Alfa")])
    d = c.post("/api/apply/batches", headers=ha, json={"job_ids": [j]}).json()
    assert d["auto_submit"] is True
    assert c.get(f"/api/jobs/{j}/fill-context", headers=ha).json()["batch"]["auto_submit"] is True
    c.put("/api/settings", headers=ha, json={"batch_auto_submit": False})  # kapatınca süren parti de gönderemez
    assert c.get(f"/api/jobs/{j}/fill-context", headers=ha).json()["batch"]["auto_submit"] is False


# --- eşzamanlılık, sınır, durdurma (HTTP'siz, LEGACY bağlam) ------------------------------------

@pytest.fixture
def legacy_db(tmp_path):
    platform_db.set_db_path(str(tmp_path / "t.db"))
    yield
    platform_db.set_db_path(None)


def _insert(n: int) -> str:
    return bt.insert_batch([{"job_id": f"j{i}", "title": f"İlan {i}", "company": f"Firma {i}",
                             "apply_url": f"https://jobs.example/{i}", "site": "jobs.example"}
                            for i in range(n)], auto_submit=False)["id"]


def test_generation_concurrency_limit(legacy_db, monkeypatch):
    """İleri bakış 1: oluşturunca 2 paket, öğe bitince/needs_user olunca birer; hep ön yazısız."""
    bid = _insert(5)
    active, peak, done, cl = [0], [0], [], []

    async def fake_start(job_id, *, force=False, include_cover_letter=True):
        cl.append(include_cover_letter)
        active[0] += 1
        peak[0] = max(peak[0], active[0])
        await asyncio.sleep(0.02)
        active[0] -= 1
        done.append(job_id)
        return {"id": f"p_{job_id}", "status": "ready"}

    monkeypatch.setattr(pk, "start_packet", fake_start)

    async def settle():
        for _ in range(100):
            await asyncio.sleep(0.01)
            if not bt.runner_alive():
                return

    async def go():
        bt.start_runner(bid)
        await settle()
        assert done == ["j0", "j1"]  # yalnız sıradaki ve bir sonraki
        bt.set_item_state(bid, "j0", "needs_user", "Ön yazı")
        await settle()
        assert done == ["j0", "j1", "j2"]
        bt.mark_submitted("j1")
        await settle()
        bt.set_item_state(bid, "j2", "skipped", "x")
        await settle()
        assert done == ["j0", "j1", "j2", "j3", "j4"]
        bt.set_item_state(bid, "j3", "filling")  # pencerede yer tutar: yeni paket yok
        await settle()

    asyncio.run(go())
    assert peak[0] == bt.MAX_PARALLEL == 2
    assert cl and not any(cl)  # partide ön yazı peşin üretilmez
    states = {i["job_id"]: i["state"] for i in bt.get_batch(bid)["items"]}
    assert states == {"j0": "needs_user", "j1": "submitted", "j2": "skipped", "j3": "filling", "j4": "ready"}


def test_generation_provider_limited_waiting_ai(legacy_db, monkeypatch):
    from app.ai.providers.base import ProviderLimited

    bid = _insert(4)
    n = [0]

    async def fake_start(job_id, *, force=False, include_cover_letter=True):
        n[0] += 1
        if n[0] >= 2:
            raise ProviderLimited(datetime.now(timezone.utc) + timedelta(hours=1), "claude")
        return {"id": f"p_{job_id}", "status": "ready"}

    monkeypatch.setattr(pk, "start_packet", fake_start)
    asyncio.run(bt.run_generation(bid))
    b = bt.get_batch(bid)
    states = [i["state"] for i in b["items"]]
    assert states.count("ready") == 1
    assert states.count("waiting_ai") == 3 and "needs_user" not in states
    assert "sınırı doldu" in b["message"] and b["status"] == "running"
    assert all("sınırı doldu" in i["reason"] for i in b["items"] if i["state"] == "waiting_ai")


def test_stop_cuts_batch_generation(legacy_db, monkeypatch):
    bid = _insert(3)
    gate = []

    async def hang(job_id, *, force=False, include_cover_letter=True):
        gate.append(job_id)
        await asyncio.sleep(3600)

    monkeypatch.setattr(pk, "start_packet", hang)

    async def go():
        bt.start_runner(bid)
        for _ in range(50):
            if len(gate) == 2:
                break
            await asyncio.sleep(0.01)
        assert bt.stop_user() is True
        await asyncio.sleep(0.01)

    asyncio.run(go())
    b = bt.get_batch(bid)
    assert len(gate) == 2  # en çok 2 eşzamanlı başladı
    assert b["status"] == "paused"
    assert {i["state"] for i in b["items"]} == {"queued"}
    assert not bt.runner_alive()


def test_migration_idempotent(legacy_db):
    bt.init()
    bt._inited.clear()
    bt.init()  # ikinci kez: hata yok, sütunlar yerinde
    from app.platform.db import connect

    with connect() as c:
        cols = {r[1] for r in c.execute("PRAGMA table_info(apply_batches)")}
    assert {"id", "status", "open", "auto_submit", "approved_by", "approved_job_ids", "message"} <= cols
