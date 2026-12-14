"""Site profilleri. Gerçek sağlayıcı ÇAĞRILMAZ (FakeProvider); kişi sahtedir (Deniz Yılmaz)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.ai import search_profile
from app.ai.providers import registry as reg_mod
from app.ai.providers.fake import FakeProvider
from app.platform import db as platform_db

SECRET = "sk-test-GIZLI-PROFIL-112233"
LIFE_DOC = """Deniz Yılmaz. Bilgisayar mühendisliği öğrencisi.
Deneyim: Örnek Yazılım, Backend Stajyeri, 2025-06 ile 2025-09 arası. Python ve FastAPI ile REST servisleri yazdım.
Eğitim: Ankara Örnek Üniversitesi, Bilgisayar Mühendisliği lisans, 2022 başlangıç.
Beceriler: Python, FastAPI, Docker, Git.
Diller: İngilizce B2.
"""

LONG = "Python ve FastAPI ile REST servisleri yazdım. " * 200


def linkedin_resp(_s, _p, _schema):
    return {"headline": "Backend Stajyeri, Python ve FastAPI " + "x" * 400,
            "about": LONG + " Kubernetes ile 40 mikroservis yönettim.",
            "experiences": [
                {"title": "Backend Stajyeri", "company": "Örnek Yazılım", "start": "2025-06", "end": "2025-09",
                 "description": "Python ve FastAPI ile REST servisleri yazdım. Kubernetes kümesi kurdum."},
                {"title": "Lider", "company": "Uydurma Holding", "start": "", "end": "",
                 "description": "Ekip yönettim."}],
            "education": [{"school": "Ankara Örnek Üniversitesi", "degree": "lisans",
                           "field": "Bilgisayar Mühendisliği", "start": "2022", "end": ""},
                          {"school": "Hayali Koleji", "degree": "", "field": "", "start": "", "end": ""}],
            "skills": ["Python", "FastAPI", "Docker", "Git", "Kubernetes"] + [f"Python {i}" for i in range(80)]}


def indeed_resp(s, p, schema):
    out = linkedin_resp(s, p, schema)
    out["summary"] = out.pop("about")
    return out


def kariyer_resp(_s, _p, _schema):
    return {"ozet": "Python ve FastAPI ile REST servisleri yazdım.",
            "deneyimler": [{"pozisyon": "Backend Stajyeri", "firma": "Örnek Yazılım", "baslangic": "2025-06",
                            "bitis": "2025-09", "aciklama": "REST servisleri yazdım."}],
            "egitim": [{"okul": "Ankara Örnek Üniversitesi", "derece": "lisans", "bolum": "Bilgisayar Mühendisliği",
                        "baslangic": "2022", "bitis": ""}],
            "yetenekler": ["Python", "Git"],
            "yabanci_diller": [{"dil": "İngilizce", "seviye": "B2"}, {"dil": "Almanca", "seviye": "C1"}]}


class FakeSecrets:
    def __init__(self):
        self.d = {}

    def get(self, n):
        return self.d.get(n)

    def set(self, n, v):
        self.d[n] = v

    def delete(self, n):
        self.d.pop(n, None)

    def names(self):
        return sorted(self.d)


class Env:
    def __init__(self):
        self.secrets = FakeSecrets()
        self.providers = []
        self.responder = linkedin_resp

    @property
    def calls(self):
        return [c for p in self.providers for c in p.calls]

    def factory(self, rec, secret):
        p = FakeProvider(lambda *a: self.responder(*a), secret=secret)
        self.providers.append(p)
        return p


def use_user(tmp_path, name, monkeypatch, life=LIFE_DOC):
    d = tmp_path / name
    d.mkdir(exist_ok=True)
    platform_db.set_db_path(str(d / "tph.db"))
    monkeypatch.setattr(platform_db, "default_data_dir", lambda: d / "data")
    from app.profiles import prepare
    monkeypatch.setattr(prepare, "cv_path", lambda: d / "cv.pdf")
    from app.knowledge import store
    store.init()
    if life and not store.list_documents():
        store.add_document("hayat.md", life.encode())
    return d


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(search_profile, "seed_path", lambda: tmp_path / "seed.md")
    from app.ai.style import examples
    monkeypatch.setattr(examples, "examples_dir", lambda: tmp_path / "style_examples")
    e = Env()
    e.tmp, e.mp = tmp_path, monkeypatch
    e.dir = use_user(tmp_path, "u1", monkeypatch)
    reg_mod.set_registry(reg_mod.ProviderRegistry(secrets=e.secrets))
    reg_mod.set_provider_factory(e.factory)
    yield e
    reg_mod.set_registry(None)
    reg_mod.set_provider_factory(None)
    platform_db.set_db_path(None)


@pytest.fixture
def client(env):
    from app.profiles import routes
    app = FastAPI()
    app.include_router(routes.router, prefix="/api/profiles")
    return TestClient(app)


def add_provider(task="cv"):
    reg = reg_mod.get_registry()
    p = reg.add("anthropic", "api_key", "Test", SECRET)
    reg.set_routing({task: p["id"]})
    return p


def test_linkedin_one_call_limits_and_grounding(env, client):
    add_provider()
    r = client.post("/api/profiles/linkedin/prepare", json={"lang": "tr"})
    assert r.status_code == 200, r.text
    assert len(env.calls) == 1 and env.calls[0]["schema"]["required"][0] == "headline"
    f = r.json()["fields"]
    assert set(f) == {"headline", "about", "experiences", "education", "skills"}
    assert 0 < len(f["headline"]) <= 220
    assert 0 < len(f["about"]) <= 2600
    assert "Kubernetes" not in f["about"] and "40" not in f["about"]
    assert [e["company"] for e in f["experiences"]] == ["Örnek Yazılım"]
    assert "Kubernetes" not in f["experiences"][0]["description"]
    assert "REST" in f["experiences"][0]["description"]
    assert [e["school"] for e in f["education"]] == ["Ankara Örnek Üniversitesi"]
    assert "Kubernetes" not in f["skills"] and "Python" in f["skills"] and len(f["skills"]) <= 50
    removed = " ".join(x["text"] for x in r.json()["removed"])
    assert "Uydurma Holding" in removed and "Hayali Koleji" in removed
    assert SECRET not in env.calls[0]["system"] + env.calls[0]["prompt"]


def test_kariyernet_fields_and_language_grounding(env, client):
    add_provider()
    env.responder = kariyer_resp
    r = client.post("/api/profiles/kariyernet/prepare")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["lang"] == "tr" and len(env.calls) == 1
    f = body["fields"]
    assert set(f) == {"ozet", "deneyimler", "egitim", "yetenekler", "yabanci_diller"}
    assert f["yabanci_diller"] == [{"dil": "İngilizce", "seviye": "B2"}]
    assert f["deneyimler"][0]["firma"] == "Örnek Yazılım"


def test_clip_cuts_in_code():
    from app.profiles.prepare import clip
    out = clip("kelime " * 100, 50)
    assert len(out) <= 50 and not out.endswith(" ")


def test_store_get_delete(env, client):
    add_provider()
    assert client.get("/api/profiles/linkedin").status_code == 404
    created = client.post("/api/profiles/linkedin/prepare").json()
    got = client.get("/api/profiles/linkedin")
    assert got.status_code == 200 and got.json()["fields"] == created["fields"]
    assert len(env.calls) == 1  # GET çağrı yapmaz
    assert client.delete("/api/profiles/linkedin").json() == {"ok": True}
    assert client.get("/api/profiles/linkedin").status_code == 404
    assert client.delete("/api/profiles/linkedin").status_code == 404


def test_two_users_isolated(env, client):
    add_provider()
    env.responder = indeed_resp
    r = client.post("/api/profiles/indeed/prepare")
    assert r.status_code == 200, r.text
    assert len(r.json()["fields"]["headline"]) <= 150 and len(r.json()["fields"]["summary"]) <= 2000
    use_user(env.tmp, "u2", env.mp)
    assert client.get("/api/profiles/indeed").status_code == 404
    use_user(env.tmp, "u1", env.mp)
    assert client.get("/api/profiles/indeed").status_code == 200


def test_not_configured_409_no_call(env, client):
    r = client.post("/api/profiles/linkedin/prepare")
    assert r.status_code == 409 and r.json()["detail"] and env.calls == []


def test_limited_409_no_call(env, client):
    p = add_provider()
    reg_mod.get_registry().set_limited(p["id"], datetime.now(timezone.utc) + timedelta(hours=2))
    r = client.post("/api/profiles/linkedin/prepare")
    assert r.status_code == 409 and r.json()["detail"]
    assert env.calls == [] and client.get("/api/profiles/linkedin").status_code == 404


def test_unknown_site_404(env, client):
    add_provider()
    for r in (client.post("/api/profiles/xing/prepare"), client.get("/api/profiles/xing"),
              client.delete("/api/profiles/xing")):
        assert r.status_code == 404
    assert env.calls == []


def test_cv_reason_and_file(env, client):
    add_provider()
    cv = client.post("/api/profiles/linkedin/prepare").json()["cv"]
    assert cv == {"available": False, "url": "", "filename": "", "reason": "Önce CV oluştur."}
    assert client.get("/api/profiles/cv.pdf").status_code == 404
    (env.dir / "cv.pdf").write_bytes(b"%PDF-1.4 sahte")
    cv = client.get("/api/profiles/linkedin").json()["cv"]
    assert cv["available"] and cv["url"] == "/api/profiles/cv.pdf" and cv["reason"] == ""
    assert client.get("/api/profiles/cv.pdf").content.startswith(b"%PDF")
