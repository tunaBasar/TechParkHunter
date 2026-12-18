"""Teknokent kampanyası: parklar, tarama işi, park ekleme, taslak süzgeçleri, şablon, gönderim
aralığı/günlük sınır, gelen kutusu eşleşmesi, ayar doğrulama. Ağ ve gerçek e-posta yok."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from email.message import EmailMessage
from pathlib import Path

import pytest

from app.campaign import importer, scan
from app.platform import tenancy
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401

PARK = "zz_test_park"  # özel park slug'ı testte eklenir


# ---- yardımcılar ----

def _uids():
    return tenancy.user_ids()


def _company(cid, name, source, email="", website="", description="", status="not_applied", notes=""):
    return {"id": cid, "name": name, "source": source, "email": email, "website": website,
            "description": description, "status": status, "notes": notes}


def _seed(uid, rows):
    from app.storage.db import CREATE_TABLE_SQL

    path = tenancy.user_db_path(uid)
    conn = sqlite3.connect(path)
    conn.execute(CREATE_TABLE_SQL)
    for r in rows:
        conn.execute("INSERT OR REPLACE INTO companies (id, name, source, source_name, description, website, "
                     "contact_email, application_status, notes) VALUES (?,?,?,?,?,?,?,?,?)",
                     (r["id"], r["name"], r["source"], r["source"], r["description"], r["website"],
                      r["email"], r["status"], r["notes"]))
    conn.commit()
    conn.close()


def _add_park(c, tok, name="ZZ Test Park", city="Örnekşehir"):
    r = c.post("/api/campaign/parks", json={"name": name, "city": city, "dry_run": False,
                                            "list_url": "https://park.example.com/firmalar/",
                                            "detail_pattern": "/firma/"}, headers=_h(tok))
    assert r.status_code == 201, r.text
    return r.json()


def _profile(uid, cities=("Örnekşehir",), remote=False, keywords=("Backend Developer",)):
    from app.apply.applicant import set_applicant
    from app.jobs.search_plan import save_plan

    with tenancy.use_user(uid):
        set_applicant({"first_name": "Deniz", "last_name": "Yılmaz", "email": "deniz@example.com",
                       "phone": "+90 555 000 00 00", "headline": "Backend Developer"})
        places = [{"name": c, "mode": "office"} for c in cities] + ([{"name": "", "mode": "remote"}] if remote else [])
        save_plan({"keywords": list(keywords), "places": places}, "user")


@pytest.fixture
def client(app_client, monkeypatch):
    scan.reset()
    monkeypatch.setattr("app.platform.notifications.send_push", lambda *a, **k: 0)
    yield app_client
    scan.reset()


# ---- parklar: sayılar ve kullanıcı yalıtımı ----

def test_parks_counts_and_isolation(client):
    a, b = _two_users(client)
    ta, tb = a["token"], b["token"]
    park = _add_park(client, ta)
    slug = park["slug"]
    assert park["custom"] is True and park["firms"] == 0
    ua, ub = _uids()
    rows = [_company("p1", "Alfa Yazılım", slug, "ik@alfa.example.com", "https://alfa.example.com"),
            _company("p2", "Beta Savunma", slug, "info@beta.example.com"),
            _company("p3", "Gama", slug)]
    _seed(ua, rows)
    _seed(ub, rows)
    # A kullanıcısı p1'e yazdı, cevap geldi; p2 geri döndü.
    from app.outreach import store

    with tenancy.use_user(ua):
        i1 = store.create_item({"type": "email", "to_addr": "ik@alfa.example.com", "tk_company_id": "p1",
                                "company": "Alfa Yazılım"})
        store.update(i1, {"status": "replied"})
        i2 = store.create_item({"type": "email", "to_addr": "info@beta.example.com", "tk_company_id": "p2",
                                "company": "Beta Savunma"})
        store.update(i2, {"status": "bounced"})
    ra = {p["slug"]: p for p in client.get("/api/campaign/parks", headers=_h(ta)).json()}
    rb = {p["slug"]: p for p in client.get("/api/campaign/parks", headers=_h(tb)).json()}
    assert {k: ra[slug][k] for k in ("firms", "with_email", "emailed", "replied", "bounced")} == \
        {"firms": 3, "with_email": 2, "emailed": 2, "replied": 1, "bounced": 1}
    assert {k: rb[slug][k] for k in ("firms", "with_email", "emailed", "replied", "bounced")} == \
        {"firms": 3, "with_email": 2, "emailed": 0, "replied": 0, "bounced": 0}
    # Hazır site tanımları da listede
    assert any(not p["custom"] for p in ra.values())
    assert set(ra[slug]) >= {"slug", "name", "city", "firms", "with_email", "emailed", "replied", "bounced",
                             "last_scan_at", "custom"}


# ---- tarama işi ----

def _wait_state(c, tok, states=("done", "cancelled", "error"), timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        j = c.get("/api/campaign/jobs/current", headers=_h(tok)).json()
        if j["state"] in states:
            return j
        time.sleep(0.02)
    raise AssertionError(f"iş bitmedi: {j}")


def test_scan_job_progress_lock_and_cancel(client, monkeypatch):
    a, b = _two_users(client)
    ta, tb = a["token"], b["token"]
    slug = _add_park(client, ta)["slug"]
    from app.storage.models import Company

    gate = {"ev": None, "seen": []}

    async def fake_list(park, on_progress, cancelled):
        on_progress(1, 2)
        if gate["ev"] is not None:
            await gate["ev"].wait()
        on_progress(2, 2)
        return [Company(id=f"{slug}_alfa", name="Alfa Yazılım"),
                Company(id=f"{slug}_beta", name="Beta Teknoloji", website="https://beta.example.com",
                        full_description="Savunma için gömülü yazılım geliştiriyoruz")]

    async def fake_guess(name, city):
        gate["seen"].append(("guess", name, city))
        return "https://alfa.example.com" if name.startswith("Alfa") else None

    async def fake_email(site):
        gate["seen"].append(("email", site))
        return {"https://alfa.example.com": "IK@alfa.example.com", "https://beta.example.com": "info@beta.example.com"}[site]

    def fake_page(url):  # tahmin edilen site firmaya ait: ad başlıkta, adres parkın şehrinde
        return ("<title>Alfa Yazılım</title><footer>Alfa Yazılım, Örnekşehir</footer>"
                if url.rstrip("/") == "https://alfa.example.com" else None)

    monkeypatch.setattr(scan, "list_companies", fake_list)
    monkeypatch.setattr(scan, "guess_website", fake_guess)
    monkeypatch.setattr(scan, "find_email", fake_email)
    monkeypatch.setattr(scan, "fetch_page", fake_page)

    assert client.get("/api/campaign/jobs/current", headers=_h(ta)).json()["state"] == "idle"
    r = client.post(f"/api/campaign/parks/{slug}/scan", headers=_h(ta))
    assert r.status_code == 202 and r.json()["state"] == "running"
    j = _wait_state(client, ta)
    assert j["state"] == "done", j
    assert j["result"] == {"found": 2, "new": 2, "websites": 1, "emails": 2}
    assert j["phase"] == "emails" and j["done"] == j["total"] == 2
    assert ("guess", "Alfa Yazılım", "Örnekşehir") in gate["seen"]
    parks = {p["slug"]: p for p in client.get("/api/campaign/parks", headers=_h(tb)).json()}
    assert parks[slug]["firms"] == 2 and parks[slug]["with_email"] == 2 and parks[slug]["last_scan_at"]
    # Detay metni açıklamaya girdi (sektör süzgeci kullanır)
    with tenancy.use_user(_uids()[1]):
        from app.campaign.parks import user_companies
        beta = next(c for c in user_companies([slug]) if c["name"] == "Beta Teknoloji")
        assert "gömülü yazılım" in beta["description"]
        assert beta["contact_email"] == "info@beta.example.com"
    assert client.post("/api/campaign/parks/yok_boyle/scan", headers=_h(ta)).status_code == 404

    # Tek seferde tek tarama + Durdur
    holder = {}

    async def make_event():
        holder["ev"] = asyncio.Event()

    def fake_list2(park, on_progress, cancelled):
        async def inner():
            on_progress(1, 5)
            await asyncio.sleep(30)
            return []
        return inner()

    monkeypatch.setattr(scan, "list_companies", fake_list2)
    r = client.post(f"/api/campaign/parks/{slug}/scan", headers=_h(ta))
    assert r.status_code == 202
    time.sleep(0.1)
    j = client.get("/api/campaign/jobs/current", headers=_h(ta)).json()
    assert j["state"] == "running" and (j["done"], j["total"]) == (1, 5) and j["phase"] == "list"
    busy = client.post(f"/api/campaign/parks/{slug}/scan", headers=_h(tb))
    assert busy.status_code == 409
    # B'nin işi yok: A'nınkini göremez, durduramaz
    assert client.get("/api/campaign/jobs/current", headers=_h(tb)).json()["state"] == "idle"
    client.post("/api/campaign/jobs/current/cancel", headers=_h(tb))
    assert client.get("/api/campaign/jobs/current", headers=_h(ta)).json()["state"] == "running"
    r = client.post("/api/campaign/jobs/current/cancel", headers=_h(ta))
    assert r.json()["state"] == "cancelled"
    j = _wait_state(client, ta, ("cancelled",))
    assert j["finished_at"]
    assert client.post(f"/api/campaign/parks/{slug}/scan", headers=_h(tb)).status_code == 202


def test_bulk_scan_order_errors_cancel_and_limits(client, monkeypatch):
    a, b = _two_users(client)
    ta, tb = a["token"], b["token"]
    s1 = _add_park(client, ta, "ZZ Bir Park")["slug"]
    s2 = _add_park(client, ta, "ZZ Iki Park")["slug"]
    s3 = _add_park(client, ta, "ZZ Uc Park")["slug"]
    from app.storage.models import Company

    order = []
    gate = {"hold": None}

    async def fake_list(park, on_progress, cancelled):
        order.append(park["slug"])
        if park["slug"] == s2:
            raise RuntimeError("liste okunamadı")
        if park["slug"] == gate["hold"]:
            on_progress(1, 5)
            await asyncio.sleep(30)
        return [Company(id=f"{park['slug']}_x", name="Alfa Yazılım", website="https://alfa.example.com")]

    async def fake_guess(name, city):
        return None

    async def fake_email(site):
        return "ik@alfa.example.com"

    monkeypatch.setattr(scan, "list_companies", fake_list)
    monkeypatch.setattr(scan, "guess_website", fake_guess)
    monkeypatch.setattr(scan, "find_email", fake_email)
    H = _h(ta)
    assert client.post("/api/campaign/scan", json={"slugs": []}, headers=H).status_code == 400
    assert client.post("/api/campaign/scan", json={"slugs": [s1, "yok_boyle"]}, headers=H).status_code == 404
    assert client.post("/api/campaign/scan", json={"slugs": [f"p{i}" for i in range(31)]},
                       headers=H).status_code == 400

    r = client.post("/api/campaign/scan", json={"slugs": [s1, s2, s1, s3]}, headers=H)
    assert r.status_code == 202 and r.json()["parks_total"] == 3
    j = _wait_state(client, ta)
    assert j["state"] == "done" and order == [s1, s2, s3]
    assert j["parks_done"] == 3 and j["current_park"] is None
    assert [x["slug"] for x in j["results"]] == [s1, s2, s3]
    assert j["results"][0] == {"slug": s1, "name": "ZZ Bir Park", "found": 1, "new": 1, "with_email": 1}
    assert "liste okunamadı" in j["results"][1]["error"] and j["results"][1]["found"] == 0
    assert "error" not in j["results"][2]
    assert j["result"]["found"] == 2 and j["result"]["new"] == 2

    # Durdur: biten park kalır, iş cancelled; kilit 409; başkası durduramaz
    before3 = {p["slug"]: p["last_scan_at"] for p in client.get("/api/campaign/parks", headers=H).json()}[s3]
    order.clear()
    gate["hold"] = s3
    r = client.post("/api/campaign/scan", json={"slugs": [s1, s3]}, headers=H)
    assert r.status_code == 202
    end = time.time() + 5
    while time.time() < end:
        j = client.get("/api/campaign/jobs/current", headers=H).json()
        if j["parks_done"] == 1 and j["done"] == 1 and j["phase"] == "list":
            break
        time.sleep(0.02)
    assert j["parks_done"] == 1 and j["current_park"] == {"slug": s3, "name": "ZZ Uc Park"}
    assert (j["done"], j["total"]) == (1, 5)
    assert client.post("/api/campaign/scan", json={"slugs": [s1]}, headers=_h(tb)).status_code == 409
    client.post("/api/campaign/jobs/current/cancel", headers=_h(tb))
    assert client.get("/api/campaign/jobs/current", headers=H).json()["state"] == "running"
    client.post("/api/campaign/jobs/current/cancel", headers=H)
    j = _wait_state(client, ta, ("cancelled",))
    assert [x["slug"] for x in j["results"]] == [s1] and j["finished_at"]
    pk = {p["slug"]: p for p in client.get("/api/campaign/parks", headers=H).json()}
    assert pk[s1]["last_scan_at"] and pk[s3]["last_scan_at"] == before3

    # Tek park ucu aynı yolu kullanır
    gate["hold"] = None
    r = client.post(f"/api/campaign/parks/{s1}/scan", headers=H)
    assert r.status_code == 202 and r.json()["parks_total"] == 1
    j = _wait_state(client, ta)
    assert j["state"] == "done" and j["slug"] == s1 and j["parks_done"] == 1 and len(j["results"]) == 1


# ---- park ekleme: önizleme ve kaydet ----

class FakeReader:
    def __init__(self):
        menu = "Ana sayfa\nFirmalar\nYazılım ve Bilişim Kümesi\nİletişim"
        self.lists = {
            "https://park.example.com/firmalar/": importer.ListPage(
                [(f"https://park.example.com/firma/f{i}", f"Firma {i}") for i in range(1, 4)]
                + [("https://park.example.com/firmalar/?page=2", "Sonraki"), ("https://x.example.org/", "dış")]),
            "https://park.example.com/firmalar/?page=2": importer.ListPage(
                [(f"https://park.example.com/firma/f{i}", f"Firma {i}") for i in range(4, 6)]),
        }
        self.details = {
            f"https://park.example.com/firma/f{i}": importer.DetailPage(
                [f"Delta{i} Savunma A.Ş."],
                [f"https://www.delta{i}.example.com/", "https://facebook.com/park", f"mailto:ik@delta{i}.example.com",
                 "mailto:info@park.example.com"],
                f"{menu}\nDelta{i} Savunma A.Ş.\nFaaliyet Alanı\nGömülü yazılım ve simülasyon {i}\n{menu}")
            for i in range(1, 6)}

    async def list_page(self, url):
        return self.lists.get(url)

    async def detail_page(self, url):
        return self.details.get(url)


def test_add_park_preview_then_save(client, monkeypatch):
    a, _b = _two_users(client)
    ta = a["token"]

    async def fake_with_playwright(fn):
        return await fn(FakeReader())

    monkeypatch.setattr(importer, "with_playwright", fake_with_playwright)
    body = {"name": "Örnek Teknokent", "city": "Örnekşehir", "list_url": "https://park.example.com/firmalar/",
            "dry_run": True}
    r = client.post("/api/campaign/parks", json=body, headers=_h(ta))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["detail_pattern"] == "/firma/"  # desen verilmedi, linklerden tahmin edildi
    assert out["found"] == 5 and len(out["sample"]) == 5
    s = out["sample"][0]
    assert s == {"name": "Delta1 Savunma A.Ş.", "website": "https://www.delta1.example.com",
                 "email": "ik@delta1.example.com", "detail_url": "https://park.example.com/firma/f1"}
    # Önizleme kaydetmez
    assert not any(p["name"] == "Örnek Teknokent" for p in client.get("/api/campaign/parks", headers=_h(ta)).json())
    assert client.post("/api/campaign/parks", json={**body, "list_url": "ftp://x"}, headers=_h(ta)).status_code == 400
    assert client.post("/api/campaign/parks", json={**body, "name": "  "}, headers=_h(ta)).status_code == 400
    r = client.post("/api/campaign/parks", json={**body, "dry_run": False, "detail_pattern": "/firma/"}, headers=_h(ta))
    assert r.status_code == 201 and r.json()["slug"] == "ornek_teknokent" and r.json()["city"] == "Örnekşehir"
    assert client.post("/api/campaign/parks", json={**body, "dry_run": False}, headers=_h(ta)).status_code == 409
    with tenancy.shared_connect() as c:
        row = c.execute("SELECT created_by, detail_pattern FROM campaign_parks WHERE slug='ornek_teknokent'").fetchone()
    assert row["created_by"] == _uids()[0] and row["detail_pattern"] == "/firma/"


def test_importer_strips_menu_and_keeps_activity():
    async def go():
        return await importer.collect(FakeReader(), "https://park.example.com/firmalar/", "/firma/")

    pattern, firms = asyncio.run(go())
    assert len(firms) == 5
    for f in firms:
        assert f.description.startswith("Gömülü yazılım")
        assert "Bilişim Kümesi" not in f.description  # park menüsü açıklamaya girmez


# ---- taslak hazırlama: süzgeçler ----

def _prepare_env(client, *, remote=False, sector=True):
    a, _b = _two_users(client)
    ta = a["token"]
    slug = _add_park(client, ta)["slug"]
    other = _add_park(client, ta, name="Uzak Park", city="Başkaşehir")["slug"]
    ua = _uids()[0]
    _profile(ua)
    rows = [
        _company("ok1", "Alfa Yazılım A.Ş.", slug, "ik@alfayazilim.example.com", "https://alfayazilim.example.com"),
        # adında yazılım yok ama faaliyet alanı backend: elenmez (bilinen sorun)
        _company("ok2", "Kartal Savunma A.Ş.", slug, "kariyer@kartalsavunma.example.com",
                 "https://kartalsavunma.example.com", description="Savunma sanayii için backend ve gömülü sistemler"),
        _company("noemail", "Sessiz Firma", slug),
        _company("bad", "Hatalı Firma", slug, "yok-adres"),
        _company("bounce", "Dönen Yazılım", slug, "ik@donenyazilim.example.com"),
        _company("sent", "Eski Yazılım", slug, "ik@eskiyazilim.example.com"),
        _company("applied", "Başvurulu Yazılım", slug, "ik@basvuruluyazilim.example.com", status="applied"),
        _company("appl2", "Ortak Yazılım A.Ş.", slug, "ik@ortakyazilim.example.com"),
        _company("susp", "Şüpheli Yazılım", slug, "support@colorlib.example.com"),
        _company("irr", "Tarla Gıda A.Ş.", slug, "ik@tarlagida.example.com", description="Organik tarım ürünleri"),
        _company("far", "Uzak Yazılım", other, "ik@uzakyazilim.example.com"),
    ]
    _seed(ua, rows)
    with tenancy.use_user(ua):
        from app.config import settings
        from app.email.history import record_bounce, record_sent
        from app.platform import applications as apps
        from app.platform.settings import set_setting

        outbox = Path(settings.DATA_DIR) / "outbox"
        record_bounce(outbox, "ik@donenyazilim.example.com", "test")
        record_sent(outbox, {"id": "x", "to": "ik@eskiyazilim.example.com"})
        apps.insert_records([{"company": "Ortak Yazılım", "position": "Backend", "channel": "web",
                              "applied_at": "2026-12-01", "status": "Başvuruldu", "source_ref": "t:1"}])
        set_setting("campaign_settings", {"cities_office": ["Örnekşehir"], "allow_remote": remote,
                                          "sector_filter": sector, "extra_keywords": []})
    return ta, slug, other, ua


def test_prepare_filters_each_reason(client):
    ta, slug, other, ua = _prepare_env(client)
    r = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": [slug, other], "limit": 50}, headers=_h(ta))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["prepared"] == 2
    assert out["skipped"] == {"no_email": 2, "bounced": 1, "already_emailed": 1, "applied": 2,
                              "unverified_site": 0, "suspicious": 1, "out_of_city": 1, "irrelevant": 1}
    q = client.get("/api/queue?campaign=true", headers=_h(ta)).json()
    assert {i["tk_company_id"] for i in q} == {"ok1", "ok2"}
    assert all(i["campaign"] is True and i["campaign_park"] == slug and i["status"] == "draft"
               and i["type"] == "email" for i in q)
    assert client.get("/api/queue?campaign=false", headers=_h(ta)).json() == []
    # İkinci kez: aynı firmalar tekrar önerilmez
    again = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": [slug], "limit": 50}, headers=_h(ta)).json()
    assert again["prepared"] == 0 and again["skipped"]["already_emailed"] == 3
    assert client.post("/api/campaign/prepare", json={"use_template": True, "slugs": ["yok"]}, headers=_h(ta)).status_code == 404


def test_prepare_remote_and_sector_off_and_limit(client):
    ta, slug, other, ua = _prepare_env(client, remote=True, sector=False)
    out = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": [slug, other], "limit": 2}, headers=_h(ta)).json()
    assert out["prepared"] == 2
    out = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": [slug, other], "limit": 50}, headers=_h(ta)).json()
    assert out["prepared"] == 2  # tarım firması ve uzak park da (uzaktan açık, sektör kapalı)
    assert out["skipped"]["out_of_city"] == 0 and out["skipped"]["irrelevant"] == 0


def test_prepare_needs_applicant_name(client):
    a, _ = _two_users(client)
    slug = _add_park(client, a["token"])["slug"]
    r = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": [slug]}, headers=_h(a["token"]))
    assert r.status_code == 409 and "Başvuran" in r.json()["detail"]


# ---- şablon ----

def test_template_without_ai_and_no_personal_constants(monkeypatch):
    from app.campaign import template

    def boom(*a, **k):
        raise AssertionError("şablon yapay zeka çağırmamalı")

    monkeypatch.setattr("app.ai.email_template_v2.build_email", boom)
    p = template.Profile(name="Deniz Yılmaz", email="deniz@example.com", phone="+90 555 000 00 00",
                         github="github.com/deniz-ornek", role="Backend Developer", university="Örnek Üniversitesi",
                         degree="Bilgisayar Mühendisliği", graduation_year="2027", skills=["Python", "SQL"],
                         cities_office=["Örnekşehir"], allow_remote=True)
    subject, body = template.build(p, "ALFA YAZILIM VE TEKNOLOJİ A.Ş.", "Örnek Teknokent", "Örnekşehir")
    assert subject == "Backend Developer başvurusu - Deniz Yılmaz"
    assert body.startswith("Merhaba Alfa ekibi,")
    for s in ("Deniz Yılmaz", "Örnek Teknokent", "Python, SQL", "Örnekşehir için yerinde", "CV'm ekte",
              "deniz@example.com", "GitHub: github.com/deniz-ornek"):
        assert s in body
    assert "(" not in body and "—" not in body
    _s, other = template.build(p, "Beta", "Uzak Park", "Başkaşehir")
    assert "Uzaktan çalışmaya uygunum; yerinde çalışmayı Örnekşehir için değerlendiriyorum." in other
    p.has_cv = False
    assert "CV'm ekte" not in template.build(p, "Beta", "Park")[1]
    src = (Path(template.__file__)).read_text(encoding="utf-8") + \
        (Path(template.__file__).parent / "prepare.py").read_text(encoding="utf-8") + \
        (Path(template.__file__).parent / "config.py").read_text(encoding="utf-8")
    for personal in ("Tunahan", "Başar", "basartuna", "Isparta", "İzmir", "Izmir", "Ankara", "ErgoSafe",
                     "tunabasar", "Spring Boot"):
        assert personal not in src


# ---- gönderim aralığı ve günlük sınır (sahte saat) ----

def test_email_gap_and_daily_limit(tmp_path, monkeypatch):
    from app.outreach import sender, store
    from app.platform import applications as apps
    from app.platform.db import set_db_path
    from app.platform.settings import set_setting

    set_db_path(str(tmp_path / "t.db"))
    try:
        store.init()
        apps.init()
        set_setting("daily_email_limit", 2)
        day = {"d": "2026-12-11"}
        monkeypatch.setattr(store, "today", lambda: day["d"])
        ids = []
        for i in range(3):
            iid = store.create_item({"type": "email", "to_addr": f"ik@firma{i}.example.com", "subject": "s",
                                     "body": "b", "company": f"Firma{i}", "company_key": f"firma{i}",
                                     "campaign": "zz"})
            store.transition(iid, "draft", "approved")
            ids.append(iid)

        class FakeSMTP:
            is_configured = True
            sent: list = []

            async def send_email(self, to, subject, body, attachments=None, from_name=None):
                self.sent.append(to)

        smtp = FakeSMTP()
        sleeps = []

        async def fake_sleep(s):
            sleeps.append(s)

        monkeypatch.setattr(sender.random, "uniform", lambda lo, hi: (lo, hi))
        monkeypatch.setattr(sender, "default_gap", lambda t, rand=None: sender.EMAIL_GAP_SECONDS if t == "email" else 0)
        res = asyncio.run(sender.run_queue(sleep=fake_sleep, email_service=smtp, outbox_dir=tmp_path / "ob"))
        assert res["sent"] == 2 and len(smtp.sent) == 2
        assert sleeps == [(60.0, 120.0)]  # mailler arası 60-120 sn
        assert store.get(ids[2])["status"] == "approved"  # sınır doldu, yarına kaldı
        assert sender.remaining_today("email") == 0
        day["d"] = "2026-12-12"  # ertesi gün
        res = asyncio.run(sender.run_queue(sleep=fake_sleep, email_service=smtp, outbox_dir=tmp_path / "ob"))
        assert res["sent"] == 1 and store.get(ids[2])["status"] == "sent"
    finally:
        set_db_path(None)


def test_default_gap_ranges():
    from app.outreach import sender

    seen = [sender.default_gap("email") for _ in range(200)]
    assert all(60 <= g <= 120 for g in seen)
    assert all(120 <= sender.default_gap("linkedin_invite") <= 300 for _ in range(50))


# ---- gelen kutusu: geri dönüş ve cevap eşleşmesi ----

def _msg(frm, subject, body="", **headers):
    m = EmailMessage()
    m["From"] = frm
    m["To"] = "deniz@example.com"
    m["Subject"] = subject
    m["Message-ID"] = f"<{abs(hash((frm, subject)))}@example.com>"
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    m.set_content(body or "metin")
    return m


def test_inbox_reply_and_bounce_match_campaign(client):
    ta, slug, other, ua = _prepare_env(client)
    out = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": [slug], "limit": 50}, headers=_h(ta)).json()
    assert out["prepared"] == 2
    from app.config import settings
    from app.outreach import inbox, sender, store
    from app.platform import applications as apps

    with tenancy.use_user(ua):
        items = {i["tk_company_id"]: i for i in store.list_items("email", campaign=True)}
        for it in items.values():  # gönderilmiş say (gerçek gönderim yok)
            store.update(it["id"], {"status": "sent", "sent_at": store.now_iso(), "sent_day": store.today()})
            sender._finish(store.get(it["id"]))
        outbox = Path(settings.DATA_DIR) / "outbox"
        msgs = [
            # cevap yazdığımız adresten değil, aynı şirketin başka adresinden geldi
            _msg("Kartal İK <insankaynaklari@kartalsavunma.example.com>", "Re: Backend Developer başvurusu"),
            _msg("Mail Delivery Subsystem <mailer-daemon@googlemail.com>", "Delivery Status Notification (Failure)",
                 "Adres bulunamadı", X_Failed_Recipients="ik@alfayazilim.example.com"),
            _msg("Biri <biri@gmail.com>", "Merhaba"),
        ]
        counts = inbox.process_messages(msgs, outbox)
        assert counts["reply"] == 1 and counts["bounce"] == 1 and counts["other"] == 1
        assert store.get(items["ok2"]["id"])["status"] == "replied"
        assert store.get(items["ok1"]["id"])["status"] == "bounced"
        rows = {r["source_ref"]: r for r in apps.list_applications()}
        assert rows[f"outreach:{items['ok2']['id']}"]["stage"] == "replied"
        assert "ik@alfayazilim.example.com" in (outbox / "bounced.txt").read_text()
        # Aynı mesajlar tekrar işlenmez
        assert inbox.process_messages(msgs, outbox)["reply"] == 0
    parks = {p["slug"]: p for p in client.get("/api/campaign/parks", headers=_h(ta)).json()}
    assert parks[slug]["replied"] == 1 and parks[slug]["bounced"] == 2  # Alfa + önceden dönen
    # Geri dönen adres bir daha önerilmez: firmayı yeniden "başvurulmadı" yapıp kuyruktan silsek bile
    with tenancy.use_user(ua):
        store.delete(items["ok1"]["id"])
    conn = sqlite3.connect(tenancy.user_db_path(ua))
    conn.execute("UPDATE companies SET application_status='not_applied' WHERE id='ok1'")
    conn.commit(); conn.close()
    again = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": [slug], "limit": 50}, headers=_h(ta)).json()
    assert again["prepared"] == 0 and again["skipped"]["bounced"] >= 2


def test_classify_domain_match_skips_free_mail():
    from app.outreach import inbox

    ours = {"info@acme.example.com", "someone@gmail.com"}
    d = inbox.company_domains(ours)
    assert d == {"acme.example.com": "info@acme.example.com"}
    r = inbox.classify(_msg("hr@acme.example.com", "Re: başvuru"), ours, d)
    assert r["kind"] == "reply" and r["matched"] == "info@acme.example.com"
    assert inbox.classify(_msg("other@gmail.com", "Re: başvuru"), ours, d)["kind"] == "other"


# ---- ayarlar ----

def test_campaign_settings_defaults_and_validation(client):
    a, _ = _two_users(client)
    ta = a["token"]
    ua = _uids()[0]
    _profile(ua, cities=("Örnekşehir", "Başkaşehir"), remote=True, keywords=("Backend Developer", "Python"))
    with tenancy.use_user(ua):
        from app.knowledge.store import add_document
        add_document("hayat.md", "Deniz Yılmaz. PostgreSQL ve Docker ile servisler geliştirdim.".encode())
    cs = client.get("/api/settings", headers=_h(ta)).json()["campaign_settings"]
    assert cs["cities_office"] == ["Örnekşehir", "Başkaşehir"] and cs["allow_remote"] is True
    assert cs["sector_filter"] is True and cs["extra_keywords"] == [] and cs["customized"] is False
    assert {"Backend Developer", "Python"} <= set(cs["keywords"])
    assert any(k.lower() in ("postgresql", "docker") for k in cs["keywords"])  # Hayat Belgesi becerisi
    r = client.put("/api/settings", json={"campaign_settings": {"cities_office": ["Üçüncüşehir"],
                                                                 "extra_keywords": ["simülasyon"],
                                                                 "keywords": ["yok sayılır"]}}, headers=_h(ta))
    assert r.status_code == 200, r.text
    cs = r.json()["campaign_settings"]
    assert cs["cities_office"] == ["Üçüncüşehir"] and cs["allow_remote"] is True and cs["customized"] is True
    assert "simülasyon" in cs["keywords"] and "yok sayılır" not in cs["keywords"]
    for bad in ({"cities_office": "Örnekşehir"}, {"cities_office": [""]}, {"allow_remote": "evet"},
                {"extra_keywords": ["x" * 81]}, {"extra_keywords": [f"k{i}" for i in range(31)]},
                {"cities_office": [f"ş{i}" for i in range(21)]}, ["liste"]):
        assert client.put("/api/settings", json={"campaign_settings": bad}, headers=_h(ta)).status_code == 400, bad
    r = client.put("/api/settings", json={"campaign_settings": None}, headers=_h(ta))
    assert r.json()["campaign_settings"]["customized"] is False
    assert r.json()["campaign_settings"]["cities_office"] == ["Örnekşehir", "Başkaşehir"]


def test_match_terms_drop_role_words():
    from app.campaign.config import match_terms

    t = match_terms(["Backend Developer", "Go", "C#", "Yazılım Mühendisi"])
    assert "backend developer" in t and "backend" in t and "developer" not in t
    assert "go" not in t and "c#" in t and "yazilim" in t and "muhendisi" not in t


# ---- yapay zekayla yazım + bağımsız inceleme (sahte sağlayıcı) ----

from datetime import datetime, timedelta, timezone  # noqa: E402

from app.ai.providers.base import ProviderLimited  # noqa: E402


class FakeAI:
    """Görev başına çağrıları kaydeder; eşzamanlılığı ölçer."""

    def __init__(self, review=None, limit_after=None, delay=0.02):
        self.calls: list[dict] = []
        self.active = 0
        self.max_active = 0
        self.review = review or (lambda c: {"ok": True, "issues": []})
        self.limit_after = limit_after  # bu kadar yazım çağrısından sonra 429
        self.delay = delay

    async def run_task(self, task, system, prompt, schema=None, **kw):
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(self.delay)
            self.calls.append({"task": task, "system": system, "prompt": prompt})
            if task == "outreach":
                n = sum(1 for c in self.calls if c["task"] == "outreach")
                if self.limit_after is not None and n > self.limit_after:
                    raise ProviderLimited(datetime.now(timezone.utc) + timedelta(hours=2), "claude")
                firm = prompt.split("Firma: ", 1)[1].splitlines()[0]
                return {"subject": f"Başvuru {firm}", "body": f"Merhaba {firm} ekibi, YAZIM-{n} gövdesi."}
            return self.review(prompt)
        finally:
            self.active -= 1


def _install_ai(monkeypatch, ai, available=True, reason=""):
    from app.campaign import drafting

    finals = []

    async def fake_finalize(text, context):
        finals.append(text)
        return text.strip() + " [doğrulandı]"

    monkeypatch.setattr(drafting, "run_task", ai.run_task)
    monkeypatch.setattr(drafting, "finalize", fake_finalize)
    monkeypatch.setattr(drafting, "ai_status", lambda: {"available": available, "reason": reason, "label": "Claude"})
    return finals


def _ai_env(client, monkeypatch, n=5):
    a, _ = _two_users(client)
    ta = a["token"]
    slug = _add_park(client, ta)["slug"]
    ua = _uids()[0]
    _profile(ua)
    _seed(ua, [_company(f"f{i}", f"Firma{i} Yazılım", slug, f"ik@firma{i}yazilim.example.com",
                        f"https://firma{i}yazilim.example.com", description=f"Backend ürünleri {i}")
               for i in range(n)])
    with tenancy.use_user(ua):
        from app.knowledge.store import add_document
        add_document("hayat.md", "Deniz Yılmaz. Python ile backend servisleri geliştirdim.".encode())
    return ta, slug, ua


def test_ai_drafts_independent_review_and_concurrency(client, monkeypatch):
    ta, slug, ua = _ai_env(client, monkeypatch, n=5)

    def review(prompt):
        if "Firma2" in prompt.split("İNCELENECEK MAIL", 1)[1]:
            return {"ok": False, "issues": ["Parantez içi açıklama var"], "subject": "Düzeltilmiş konu",
                    "body": "Merhaba Firma2 ekibi, düzeltilmiş gövde."}
        return {"ok": True, "issues": []}

    ai = FakeAI(review=review)
    finals = _install_ai(monkeypatch, ai)
    r = client.post("/api/campaign/prepare", json={"slugs": [slug], "limit": 50}, headers=_h(ta))
    out = r.json()
    assert out["mode"] == "ai" and out["candidates"] == 5 and out["calls_estimate"] == 10, out
    j = _wait_state(client, ta, ("done", "limited", "error", "cancelled"))
    assert j["kind"] == "draft" and j["state"] == "done", j
    assert j["done"] == j["total"] == 5 and j["result"]["prepared"] == 5 and j["result"]["revised"] == 1
    assert ai.max_active <= 2 and ai.max_active == 2
    writes = [c for c in ai.calls if c["task"] == "outreach"]
    reviews = [c for c in ai.calls if c["task"] == "validate"]
    assert len(writes) == 5 and len(reviews) == 5
    for rv in reviews:
        # bağımsız bağlam: yazım sisteminin ve istemindeki başvuran bölümünün hiçbiri incelemede yok
        assert rv["system"] != writes[0]["system"] and "BAŞVURAN:" not in rv["prompt"]
        assert "HAYAT BELGESİ" in rv["prompt"] and "Python ile backend" in rv["prompt"]
        assert "[doğrulandı]" in rv["prompt"]  # incelenen metin finalize'dan geçmiş taslak
    q = {i["company"]: i for i in client.get("/api/queue?campaign=true", headers=_h(ta)).json()}
    fixed = q["Firma2 Yazılım"]
    assert fixed["subject"] == "Düzeltilmiş konu"
    sig = "\n\nDeniz Yılmaz\ndeniz@example.com\n+90 555 000 00 00"  # tek imza, Başvuran bilgilerinden
    assert fixed["body"] == "Merhaba Firma2 ekibi, düzeltilmiş gövde. [doğrulandı]" + sig  # yeniden doğrulandı
    assert "Merhaba Firma2 ekibi, düzeltilmiş gövde." in finals
    assert fixed["review"] == {"ok": False, "issues": ["Parantez içi açıklama var"], "revised": True}
    ok = q["Firma0 Yazılım"]
    assert ok["review"] == {"ok": True, "issues": [], "revised": False} and ok["draft_source"] == "ai"
    assert ok["body"].endswith("[doğrulandı]" + sig) and ok["body"].count("deniz@example.com") == 1


def test_ai_unavailable_asks_template_consent(client, monkeypatch):
    ta, slug, ua = _ai_env(client, monkeypatch, n=2)
    ai = FakeAI()
    _install_ai(monkeypatch, ai, available=False, reason="Claude'un kullanım sınırı doldu, 14:00'da yeniden açılır.")
    out = client.post("/api/campaign/prepare", json={"slugs": [slug]}, headers=_h(ta)).json()
    assert out["mode"] == "needs_template_consent" and "14:00" in out["reason"]
    assert out["template"]["body"].startswith("Merhaba Firma0 ekibi,") and "Deniz Yılmaz" in out["template"]["body"]
    assert ai.calls == []
    assert client.get("/api/queue?campaign=true", headers=_h(ta)).json() == []
    out = client.post("/api/campaign/prepare", json={"slugs": [slug], "use_template": True}, headers=_h(ta)).json()
    assert out["mode"] == "template" and out["prepared"] == 2
    q = client.get("/api/queue?campaign=true", headers=_h(ta)).json()
    assert all(i["draft_source"] == "template" and i["review"] is None for i in q)


def test_ai_first_call_429_asks_consent(client, monkeypatch):
    ta, slug, ua = _ai_env(client, monkeypatch, n=3)
    ai = FakeAI(limit_after=0)
    _install_ai(monkeypatch, ai)
    out = client.post("/api/campaign/prepare", json={"slugs": [slug]}, headers=_h(ta)).json()
    assert out["mode"] == "needs_template_consent" and "kullanım sınırı" in out["reason"]
    assert client.get("/api/queue?campaign=true", headers=_h(ta)).json() == []
    assert client.get("/api/campaign/jobs/current", headers=_h(ta)).json()["state"] == "idle"


def test_ai_limit_mid_job_keeps_written(client, monkeypatch):
    ta, slug, ua = _ai_env(client, monkeypatch, n=6)
    ai = FakeAI(limit_after=3)
    _install_ai(monkeypatch, ai)
    out = client.post("/api/campaign/prepare", json={"slugs": [slug]}, headers=_h(ta)).json()
    assert out["mode"] == "ai"
    j = _wait_state(client, ta, ("done", "limited", "error", "cancelled"))
    assert j["state"] == "limited" and "kullanım sınırı" in j["error"]
    assert j["result"]["prepared"] == 3 and j["result"]["remaining"] == 3 and j["result"]["reason"]
    assert len(client.get("/api/queue?campaign=true", headers=_h(ta)).json()) == 3
    # kalanlar için yeniden: yazılanlar tekrar önerilmez
    _install_ai(monkeypatch, FakeAI(), available=False, reason="sınırda")
    again = client.post("/api/campaign/prepare", json={"slugs": [slug]}, headers=_h(ta)).json()
    assert again["candidates"] == 3 and again["skipped"]["already_emailed"] == 3


def test_ai_job_cancel(client, monkeypatch):
    ta, slug, ua = _ai_env(client, monkeypatch, n=8)
    ai = FakeAI(delay=0.3)
    _install_ai(monkeypatch, ai)
    assert client.post("/api/campaign/prepare", json={"slugs": [slug]}, headers=_h(ta)).json()["mode"] == "ai"
    assert client.post(f"/api/campaign/parks/{slug}/scan", headers=_h(ta)).status_code == 409  # kendi işi sürüyor
    r = client.post("/api/campaign/jobs/current/cancel", headers=_h(ta)).json()
    assert r["state"] == "cancelled"
    j = _wait_state(client, ta, ("cancelled",))
    assert j["finished_at"] and j["result"]["prepared"] < 8


def test_ai_prompts_state_cv_attachment(client, monkeypatch):
    ta, slug, ua = _ai_env(client, monkeypatch, n=1)  # kullanıcının ana CV'si yok

    def review(prompt):
        mail = prompt.split("İNCELENECEK MAIL", 1)[1]
        if "CV eklenmeyecek" in prompt and "ekte" in mail:
            return {"ok": False, "issues": ["CV ekli değil ama 'ekte' deniyor"], "body": "Merhaba, düzeltildi."}
        return {"ok": True, "issues": []}

    ai = FakeAI(review=review)

    async def writer(task, system, prompt, schema=None, **kw):
        ai.calls.append({"task": task, "system": system, "prompt": prompt})
        if task == "outreach":
            return {"subject": "Başvuru", "body": "Merhaba Firma0 ekibi, CV'm ekte."}
        return review(prompt)

    _install_ai(monkeypatch, ai)
    from app.campaign import drafting
    monkeypatch.setattr(drafting, "run_task", writer)
    client.post("/api/campaign/prepare", json={"slugs": [slug]}, headers=_h(ta))
    _wait_state(client, ta)
    w = next(c for c in ai.calls if c["task"] == "outreach")
    v = next(c for c in ai.calls if c["task"] == "validate")
    assert "CV eklenmeyecek" in w["prompt"] and "CV eklenmeyecek" in v["prompt"]
    (item,) = client.get("/api/queue?campaign=true", headers=_h(ta)).json()
    assert item["review"]["revised"] is True and "ekte" in item["review"]["issues"][0]
    assert item["attachment"] == ""


def test_smtp_connect_failure_keeps_mails_approved_and_stops(tmp_path, monkeypatch):
    """Bağlantı/giriş aşamasında kopan gönderim maili hatalıya düşürmez, turu durdurur; iletimde kopan hatalı olur."""
    from app.email.service import EmailNotSentError, EmailServiceError
    from app.outreach import sender, store
    from app.platform import applications as apps
    from app.platform.db import set_db_path
    from app.platform.settings import set_setting

    set_db_path(str(tmp_path / "t.db"))
    try:
        store.init()
        apps.init()
        set_setting("daily_email_limit", 50)
        ids = []
        for i in range(3):
            iid = store.create_item({"type": "email", "to_addr": f"ik@firma{i}.example.com", "subject": "s",
                                     "body": "b", "company": f"Firma{i}", "company_key": f"firma{i}",
                                     "campaign": "zz"})
            store.transition(iid, "draft", "approved")
            ids.append(iid)

        class DownSMTP:
            is_configured = True
            calls = 0

            async def send_email(self, *a, **k):
                self.calls += 1
                raise EmailNotSentError("Gmail SMTP bağlantısı kurulamadı, mail gönderilmedi: Connection lost")

        async def no_sleep(s):
            pass

        down = DownSMTP()
        res = asyncio.run(sender.run_queue(sleep=no_sleep, email_service=down, outbox_dir=tmp_path / "ob"))
        assert res["sent"] == 0 and down.calls == 1  # ilk kopmada tur durur
        assert [store.get(i)["status"] for i in ids] == ["approved"] * 3
        assert "Connection lost" in store.get(ids[0])["error"]

        class MidSendFail:
            is_configured = True

            async def send_email(self, *a, **k):
                raise EmailServiceError("E-posta gönderilemedi: Connection lost")

        asyncio.run(sender.send_email_item(ids[0], email_service=MidSendFail(), outbox_dir=tmp_path / "ob"))
        assert store.get(ids[0])["status"] == "failed"  # iletilmiş olabilir: tekrar denenmez
    finally:
        set_db_path(None)


def test_email_service_separates_connect_and_transmit_failures(monkeypatch):
    from aiosmtplib.errors import SMTPServerDisconnected

    from app.config import Settings
    from app.email import service as svc_mod

    class FakeClient:
        fail_at = ""
        instances: list = []

        def __init__(self, **kw):
            self.is_connected = False
            self.sent = 0
            FakeClient.instances.append(self)

        async def connect(self):
            if self.fail_at == "connect":
                raise SMTPServerDisconnected("Connection lost")
            self.is_connected = True

        async def login(self, user, pwd):
            if self.fail_at == "login":
                raise SMTPServerDisconnected("Connection lost")

        async def send_message(self, msg):
            if self.fail_at == "send":
                raise SMTPServerDisconnected("Connection lost")
            self.sent += 1

        async def quit(self):
            self.is_connected = False

        def close(self):
            self.is_connected = False

    monkeypatch.setattr(svc_mod.aiosmtplib, "SMTP", FakeClient)
    svc = svc_mod.EmailService(Settings(GMAIL_ADDRESS="deniz@example.com", GMAIL_APP_PASSWORD="x"))
    for stage in ("connect", "login"):
        FakeClient.fail_at = stage
        with pytest.raises(svc_mod.EmailNotSentError):
            asyncio.run(svc.send_email("ik@firma.example.com", "s", "b"))
    FakeClient.fail_at = "send"
    with pytest.raises(svc_mod.EmailServiceError) as ei:
        asyncio.run(svc.send_email("ik@firma.example.com", "s", "b"))
    assert not isinstance(ei.value, svc_mod.EmailNotSentError)
    FakeClient.fail_at = ""
    asyncio.run(svc.send_email("ik@firma.example.com", "s", "b"))
    assert FakeClient.instances[-1].sent == 1 and not FakeClient.instances[-1].is_connected


def test_smtp_retry_state_backoff_progress_and_retry_now(tmp_path, monkeypatch):
    """Gmail'e ulaşılamazsa durum saklanır, artan aralıkla yeniden denenir, progress'te görünür; başarıda temizlenir."""
    from datetime import datetime

    from app.email.service import EmailNotSentError, connect_error_text
    from app.outreach import routes, sender, store
    from app.platform import applications as apps
    from app.platform.db import set_db_path
    from app.platform.settings import set_setting

    assert connect_error_text(OSError("[Errno -3] Temporary failure in name resolution")).startswith("İnternet bağlantısı yok")
    set_db_path(str(tmp_path / "t.db"))
    try:
        store.init()
        apps.init()
        set_setting("daily_email_limit", 50)
        ids = []
        for i in range(2):
            iid = store.create_item({"type": "email", "to_addr": f"ik@firma{i}.example.com", "subject": "s",
                                     "body": "b", "company": f"Firma{i}", "company_key": f"firma{i}",
                                     "campaign": "zz"})
            store.transition(iid, "draft", "approved")
            ids.append(iid)

        class Svc:
            is_configured = True
            down = True
            sent: list = []

            async def send_email(self, to, *a, **k):
                if self.down:
                    raise EmailNotSentError("İnternet bağlantısı yok ya da Gmail'e ulaşılamıyor. (name resolution)")
                self.sent.append(to)

        async def no_sleep(s):
            pass

        svc = Svc()
        assert sender.progress()["email_retry"] is None and sender.retry_due()
        asyncio.run(sender.run_queue(sleep=no_sleep, email_service=svc, outbox_dir=tmp_path / "ob"))
        r1 = sender.email_retry()
        assert r1["attempts"] == 1 and "İnternet" in r1["error"] and not sender.retry_due()
        gap1 = datetime.fromisoformat(r1["next_attempt_at"]) - datetime.fromisoformat(r1["last_attempt_at"])
        asyncio.run(sender.run_queue(sleep=no_sleep, email_service=svc, outbox_dir=tmp_path / "ob"))
        r2 = sender.email_retry()
        gap2 = datetime.fromisoformat(r2["next_attempt_at"]) - datetime.fromisoformat(r2["last_attempt_at"])
        assert r2["attempts"] == 2 and r2["since"] == r1["since"] and gap2 > gap1  # artan bekleme
        p = sender.progress()
        assert p["email_retry"]["attempts"] == 2 and p["next_send_at"] == r2["next_attempt_at"]
        assert [store.get(i)["status"] for i in ids] == ["approved", "approved"]

        # Zamanlanmış tur bekleme dolmadan başlatmaz; kullanıcının "Şimdi tekrar dene"si başlatır.
        kicks = []
        monkeypatch.setattr(sender, "kick", lambda: kicks.append(1))
        asyncio.run(routes._scheduled_send())
        assert kicks == []
        sender.retry_now()
        assert kicks == [1] and sender.retry_due()
        asyncio.run(routes._scheduled_send())
        assert kicks == [1, 1]

        svc.down = False
        asyncio.run(sender.run_queue(sleep=no_sleep, email_service=svc, outbox_dir=tmp_path / "ob"))
        assert sender.email_retry() is None and len(svc.sent) == 2
        p = sender.progress()
        assert p["email_retry"] is None and p["last_sent_at"] and p["queued"] == 0
        assert store.get(ids[0])["error"] == ""
    finally:
        set_db_path(None)
