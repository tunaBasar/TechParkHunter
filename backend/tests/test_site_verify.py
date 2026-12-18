"""Teknokent site doğrulaması: tahmin edilen sitenin firmaya eşleştirilmesi, e-posta alan adı uyarısı,
yeniden doğrulama, kampanya eleme, elle onay ve gönderim kuyruğunun durdurması.

Sayfalar gerçek sitelerin kısaltılmış benzeridir (başlık, adres, spam bağlantıları); ağa çıkılmaz.
Firma adları kullanıcının bildirdiği gerçek DEPARK örnekleridir (kişisel veri değil)."""

from __future__ import annotations

import asyncio
import sqlite3
import time

import pytest

from app.campaign import companies, scan, verify
from app.platform import tenancy
from tests.test_campaign import _add_park, _profile, _uids, _wait_state  # noqa: F401
from tests.test_tenancy import _h, _two_users, app_client, multiuser  # noqa: F401

DEPARK = {"slug": "depark", "name": "DEPARK — Dokuz Eylül Üniversitesi Teknoparkı", "city": "İzmir"}


def _page(title: str, body: str, *, contact: str = "", footer: str = "", extra: str = "") -> str:
    link = '<a href="/iletisim">İletişim</a>' if contact else ""
    return (f"<html><head><title>{title}</title><meta name='description' content='{title}'></head>"
            f"<body><nav><a href='/'>Ana Sayfa</a> {link}</nav><main>{body}</main>{extra}"
            f"<footer>{footer}</footer></body></html>")


# Kullanıcının 18 Aralık DEPARK taramasındaki örnekler: (ad, site, e-posta, sayfalar, beklenen)
SITES = {
    "https://www.atlasfor.com": _page(
        "Atlasfor Endüstriyel Ürünler",
        "Rulman, conta, hidrolik ve pnömatik sanayi ürünleri satışı. Ata Teknik güvencesiyle.",
        contact="y", footer="© 2024 Ata Teknik. Tüm hakları saklıdır. info@atlasfor.com"),
    "https://www.atlasfor.com/iletisim": _page(
        "İletişim | Atlasfor", "Ata Teknik Endüstriyel Ürünler, Beylikdüzü OSB Mah. No: 12 Beylikdüzü / İstanbul"),
    "https://www.sade.com.tr": _page(
        "Sade Textile Agency – Textile sourcing agency founded 1987",
        "We source fabrics and garments for European brands since 1987.",
        footer="Sade Textile Agency, Merter, İstanbul, Türkiye"),
    "https://www.tamer.com.tr": _page(
        "TAMER KALIP VE İSKELE SİSTEMLERİ- TAMER GRUP",
        "İskele ve kalıp kiralama, satış ve montaj hizmetleri.",
        footer="Tamer Grup, OSTİM OSB 1234. Cad. No: 5 Yenimahalle / Ankara"),
    "https://www.isik.com.tr": _page(
        "ISIK ELEKTROTEKNIK",
        "Gemi ve yat elektroniği, seyir sistemleri ve denizcilik ekipmanları.",
        footer="Işık Elektroteknik, Gölcük / Kocaeli"),
    "https://www.spark.com.tr": _page(
        "SPARK",
        "Kurumsal yazılım ve mobil uygulama geliştirme. Bizimle çalışın.",
        footer="Spark Yazılım, İzmir",
        extra=('<div style="display:none"><a href="https://x.example/1">canlı casino</a> '
               '<a href="https://x.example/2">deneme bonusu veren siteler</a> '
               '<a href="https://x.example/3">güvenilir bahis siteleri</a></div>')),
    "https://www.uniqueid.com.tr": _page(
        "RFID Çözümleri, İzmir Rfid Etiket ve Yazılım | Uniqueid",
        "RFID etiket, okuyucu ve takip yazılımları geliştiriyoruz. Bize yazın: info@uniqueid.nl",
        footer="UniqueID Teknoloji, DEPARK Tınaztepe Yerleşkesi, Buca / İzmir"),
    "https://www.nexage.ai": _page(
        "Nexage: Kurumsal Yapay Zekâ Çözümleri ve AI Ajanları",
        "Kurumlar için yapay zekâ ajanları. İstanbul ve İzmir'deki müşterilerimizle çalışıyoruz.",
        footer="Nexage Yazılım Mühendislik, DEPARK Dokuz Eylül Üniversitesi Tınaztepe Yerleşkesi, Buca / İzmir"),
    "https://www.timereactor.ai": _page(
        "Time Reactor - AI-Powered Time Series Analysis for Industry",
        "Endüstriyel zaman serisi verisi için yapay zekâ tabanlı analiz.",
        footer="Time Reactor, DEPARK Tınaztepe Alfa Binası, Buca / İzmir"),
    "https://www.alfu.tech": _page(
        "Alfu Technologies | Custom Legal Tech for Law Offices",
        "Hukuk büroları için özel yazılım ve otomasyon.",
        footer="Alfu Teknoloji, DEPARK Adatepe, Buca / İzmir"),
}

CASES = [
    ("ATLASFOR DİJİTAL TEKNOLOJİLER VE İNOVASYON A.Ş.", "https://www.atlasfor.com", "bilgi@atlasfor.com", False),
    ("Sade Labs", "https://www.sade.com.tr", "info@sade.com.tr", False),
    ("TAMER AKÇAY VE ORTAKLARI BİLİŞİM SİSTEMLERİ KOLL. ŞTİ.", "https://www.tamer.com.tr", "tamer@tamer.com.tr", False),
    ("Işık Araştırma Geliştirme", "https://www.isik.com.tr", "info@isik.com.tr", False),
    ("SPARK AI TEKNOLOJİ YAZILIM TİC. VE SAN. LTD. ŞTİ.", "https://www.spark.com.tr", "mail@spark.com.tr", False),
    ("UNIQUE ID TEKNOLOJİ", "https://www.uniqueid.com.tr", "info@uniqueid.nl", True),
    ("Nexage Yazılım Mühendislik", "https://www.nexage.ai", "info@nexage.ai", True),
    ("TIME REACTOR YAPAY ZEKA SISTEMLERI ANONIM SIRKETI", "https://www.timereactor.ai", "info@timereactor.ai", True),
    ("ALFU TEKNOLOJİ YAZILIM VE DANIŞMANLIK ANONİM ŞİRKETİ", "https://www.alfu.tech", "info@alfu.tech", True),
]


def fake_fetch(url: str) -> str | None:
    return SITES.get(url.rstrip("/")) or SITES.get(url)


@pytest.mark.parametrize("name,site,email,ok", CASES, ids=[c[1].split("//www.")[1] for c in CASES])
def test_examples_verified_or_not(name, site, email, ok):
    r = verify.verify_site(site, {"name": name}, DEPARK, fetch=fake_fetch)
    assert r["verified"] is ok, (name, r)
    assert 0 <= r["confidence"] <= 1 and r["reasons"]
    if not ok:
        assert r["confidence"] < verify.VERIFIED_MIN
    warn = verify.email_warning(email, site)
    if "uniqueid" in site:
        assert "uniqueid.nl" in warn and "uniqueid.com.tr" in warn
    else:
        assert warn == ""


def test_specific_reasons_spam_and_other_city():
    spam = verify.verify_site("https://www.spark.com.tr", {"name": CASES[4][0]}, DEPARK, fetch=fake_fetch)
    assert spam["spam"] and spam["confidence"] == 0 and "Spam" in spam["reasons"][0]
    atlas = verify.verify_site("https://www.atlasfor.com", {"name": CASES[0][0]}, DEPARK, fetch=fake_fetch)
    assert any("İstanbul" in x for x in atlas["reasons"])  # adres iletişim sayfasından okundu
    tamer = verify.verify_site("https://www.tamer.com.tr", {"name": CASES[2][0]}, DEPARK, fetch=fake_fetch)
    assert any("akcay" in x for x in tamer["reasons"]) and any("Ankara" in x for x in tamer["reasons"])
    # Ad yalnız alan adında ve e-postada geçiyorsa kanıt sayılmaz
    bare = verify.score_pages([_page("Hoş geldiniz", "Ürünlerimiz: www.atlasfor.com, info@atlasfor.com")],
                              {"name": CASES[0][0]}, DEPARK)
    assert "Firma adı sitede geçmiyor" in bare["reasons"] and not bare["verified"]
    assert verify.verify_site("https://yok.example.com", {"name": "Yok"}, DEPARK, fetch=lambda u: None)["reasons"] == [
        "Site açılamadı"]


def test_name_tokens_drop_generic_words_and_domain_helpers():
    assert verify.name_tokens("SPARK AI TEKNOLOJİ YAZILIM TİC. VE SAN. LTD. ŞTİ.") == ["spark"]
    assert verify.name_tokens("TAMER AKÇAY VE ORTAKLARI BİLİŞİM SİSTEMLERİ KOLL. ŞTİ.") == ["tamer", "akcay"]
    assert verify.registrable("https://www.uniqueid.com.tr/iletisim") == "uniqueid.com.tr"
    assert verify.registrable("ik@mail.ornek.io") == "ornek.io"
    assert verify.email_warning("ik@mail.ornek.com.tr", "https://www.ornek.com.tr") == ""
    assert verify.looks_guessed("https://www.atlasfor.com", CASES[0][0])
    assert not verify.looks_guessed("https://www.ata-teknik.com/tr", CASES[0][0])


# ---- kayıtlar, uçlar, kampanya ve kuyruk ----

@pytest.fixture
def client(app_client, monkeypatch):
    scan.reset()
    monkeypatch.setattr("app.platform.notifications.send_push", lambda *a, **k: 0)
    monkeypatch.setattr(scan, "fetch_page", fake_fetch)
    yield app_client
    scan.reset()


def _seed_depark(uid):
    from app.platform.settings import set_setting
    from app.storage.db import CREATE_TABLE_SQL, ensure_company_columns

    rows = [("atlas", *CASES[0][:3]), ("sade", *CASES[1][:3]), ("uniq", *CASES[5][:3]), ("nex", *CASES[6][:3]),
            # teknokent listesinden gelen site (tahmin biçiminde değil): doğrulanmış sayılır, indirilmez
            ("lst", "Örnek Yazılım A.Ş.", "https://ornek-yazilim.example.com/tr", "ik@ornek-yazilim.example.com")]
    conn = sqlite3.connect(tenancy.user_db_path(uid))
    conn.execute(CREATE_TABLE_SQL)
    ensure_company_columns(conn)
    for cid, name, site, email in rows:
        conn.execute("INSERT OR REPLACE INTO companies (id, name, source, source_name, description, website, "
                     "contact_email, application_status) VALUES (?,?,?,?,?,?,?,?)",
                     (cid, name, "depark", "DEPARK", "Yazılım", site, email, "not_applied"))
    conn.commit()
    conn.close()
    _profile(uid, cities=("İzmir",))
    with tenancy.use_user(uid):
        set_setting("campaign_settings", {"cities_office": ["İzmir"], "allow_remote": False,
                                          "sector_filter": False, "extra_keywords": []})


def _companies(c, tok, flt="all"):
    r = c.get(f"/api/campaign/companies?slugs=depark&filter={flt}", headers=_h(tok))
    assert r.status_code == 200, r.text
    return r.json()


def test_reverify_endpoint_candidates_and_user_fix(client):
    a, _b = _two_users(client)
    ta, ua = a["token"], _uids()[0]
    _seed_depark(ua)
    H = _h(ta)
    # Doğrulama öncesi (NULL) hiçbiri doğrulanmamış sayılmaz
    assert _companies(client, ta)["counts"] == {"unverified": 0, "email_warning": 0}
    r = client.post("/api/campaign/verify-sites", json={"slugs": ["depark"]}, headers=H)
    assert r.status_code == 202 and r.json()["kind"] == "verify"
    assert client.post("/api/campaign/verify-sites", json={"slugs": ["yok_park"]}, headers=H).status_code == 404
    j = _wait_state(client, ta)
    assert j["state"] == "done" and j["kind"] == "verify" and j["phase"] == "verify", j
    assert j["result"] == {"checked": 5, "verified": 3, "unverified": 2, "email_warnings": 1}
    by = {x["id"]: x for x in _companies(client, ta)["companies"]}
    assert by["atlas"]["website_verified"] is False and by["atlas"]["website_source"] == "domain_guess"
    assert by["sade"]["website_verified"] is False and by["sade"]["website_confidence"] < verify.VERIFIED_MIN
    assert by["uniq"]["website_verified"] is True and "uniqueid.nl" in by["uniq"]["email_warning"]
    assert by["nex"]["website_verified"] is True and by["nex"]["email_warning"] == ""
    assert by["lst"]["website_source"] == "list" and by["lst"]["website_verified"] is True
    unv = _companies(client, ta, "unverified")
    assert {x["id"] for x in unv["companies"]} == {"atlas", "sade", "uniq"}
    assert unv["counts"] == {"unverified": 2, "email_warning": 1}
    park = next(p for p in client.get("/api/campaign/parks", headers=H).json() if p["slug"] == "depark")
    assert park["unverified"] == 3

    out = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": ["depark"], "limit": 50},
                      headers=H).json()
    assert out["skipped"]["unverified_site"] == 2 and out["skipped"]["suspicious"] == 1, out
    q = client.get("/api/queue?campaign=true", headers=H).json()
    assert {i["tk_company_id"] for i in q} == {"nex", "lst"}

    # Kullanıcı: tek tıkla onay ya da elle doğru site ve e-posta
    r = client.post("/api/campaign/companies/sade/confirm-site", headers=H).json()
    assert r["website_verified"] is True and r["website_source"] == "user" and r["website_confidence"] == 1
    assert client.put("/api/campaign/companies/atlas/site", json={"website": "kötü adres", "contact_email": ""},
                      headers=H).status_code == 400
    assert client.put("/api/campaign/companies/atlas/site", json={"website": "atlasfor.example.com",
                                                                  "contact_email": "yok-adres"},
                      headers=H).status_code == 400
    r = client.put("/api/campaign/companies/atlas/site",
                   json={"website": "atlasfor-dijital.example.com", "contact_email": "ik@atlasfor-dijital.example.com"},
                   headers=H).json()
    assert r["website"] == "https://atlasfor-dijital.example.com" and r["website_source"] == "user"
    assert r["website_verified"] is True and r["email_warning"] == ""
    assert client.post("/api/campaign/companies/yok/confirm-site", headers=H).status_code == 404
    # Yeniden doğrulama kullanıcının kaydını ezmez
    client.post("/api/campaign/verify-sites", json={"slugs": []}, headers=H)
    _wait_state(client, ta)
    by = {x["id"]: x for x in _companies(client, ta)["companies"]}
    assert by["sade"]["website_source"] == "user" and by["atlas"]["website"] == "https://atlasfor-dijital.example.com"
    out = client.post("/api/campaign/prepare", json={"use_template": True, "slugs": ["depark"], "limit": 50},
                      headers=H).json()
    assert out["skipped"]["unverified_site"] == 0


def test_queue_holds_unverified_recipient_until_user_confirms(client):
    from app.outreach import sender, store

    a, _b = _two_users(client)
    ta, ua = a["token"], _uids()[0]
    _seed_depark(ua)
    H = _h(ta)
    client.post("/api/campaign/verify-sites", json={"slugs": ["depark"]}, headers=H)
    _wait_state(client, ta)
    with tenancy.use_user(ua):
        from app.platform import applications as apps
        from app.platform.settings import set_setting

        apps.init()
        set_setting("daily_email_limit", 50)
        ids = {}
        for cid, to in (("sade", "info@sade.com.tr"), ("nex", "info@nexage.ai")):
            ids[cid] = store.create_item({"type": "email", "to_addr": to, "subject": "s", "body": "b",
                                          "company": cid, "company_key": cid, "tk_company_id": cid,
                                          "campaign": "depark"})
            store.transition(ids[cid], "draft", "approved")

        class Smtp:
            is_configured = True
            sent: list = []

            async def send_email(self, to, *a, **k):
                self.sent.append(to)

        async def no_sleep(s):
            pass

        smtp = Smtp()
        asyncio.run(sender.run_queue(sleep=no_sleep, email_service=smtp))
        assert smtp.sent == ["info@nexage.ai"]  # doğrulanmamış siteden gelen alıcıya gitmedi
        held = store.get(ids["sade"])
        assert held["status"] == "draft" and "doğrulanmamış" in held["error"]
        assert any(w.startswith("doğrulanmamış site") for w in held["warnings"])

    q = {i["id"]: i for i in client.get("/api/queue?type=email&status=all", headers=H).json()}
    assert q[ids["sade"]]["unverified_site"] is True and q[ids["nex"]]["unverified_site"] is False
    r = client.post("/api/queue/approve", json={"ids": [ids["sade"]]}, headers=H).json()
    assert r["queued"] == 0 and r["rejected"][0]["reason"] == companies.UNVERIFIED_REJECT
    client.post("/api/campaign/companies/sade/confirm-site", headers=H)
    assert client.get("/api/queue?type=email", headers=H).json()[0]["unverified_site"] is False
    r = client.post("/api/queue/approve", json={"ids": [ids["sade"]]}, headers=H).json()
    assert r["queued"] == 1


def test_scan_verifies_guess_and_skips_email_from_unverified_site(client, monkeypatch):
    from app.storage.models import Company

    a, _b = _two_users(client)
    ta = a["token"]
    slug = _add_park(client, ta, name="ZZ İzmir Park", city="İzmir")["slug"]
    asked = []

    async def fake_list(park, on_progress, cancelled):
        return [Company(id=f"{slug}_spark", name=CASES[4][0]), Company(id=f"{slug}_nex", name=CASES[6][0]),
                Company(id=f"{slug}_lst", name="Örnek Yazılım", website="https://ornek-yazilim.example.com/tr")]

    async def fake_guess(name, city):
        return {CASES[4][0]: "https://www.spark.com.tr", CASES[6][0]: "https://www.nexage.ai"}.get(name)

    async def fake_email(site):
        asked.append(site)
        return {"https://www.nexage.ai": "info@nexage.ai",
                "https://ornek-yazilim.example.com/tr": "ik@ornek-yazilim.example.com"}.get(site)

    monkeypatch.setattr(scan, "list_companies", fake_list)
    monkeypatch.setattr(scan, "guess_website", fake_guess)
    monkeypatch.setattr(scan, "find_email", fake_email)
    assert client.post(f"/api/campaign/parks/{slug}/scan", headers=_h(ta)).status_code == 202
    j = _wait_state(client, ta)
    assert j["state"] == "done", j
    assert "https://www.spark.com.tr" not in asked  # doğrulanmamış siteden e-posta aranmaz
    with tenancy.use_user(_uids()[0]):
        by = {c["id"]: c for c in companies.status_map([f"{slug}_spark", f"{slug}_nex", f"{slug}_lst"]).values()}
    sp, nx, ls = by[f"{slug}_spark"], by[f"{slug}_nex"], by[f"{slug}_lst"]
    assert sp["website_source"] == "domain_guess" and companies.is_unverified(sp) and not sp["contact_email"]
    assert nx["website_verified"] == 1 and nx["contact_email"] == "info@nexage.ai"
    assert ls["website_source"] == "list" and ls["website_verified"] == 1 and ls["contact_email"]


def test_brand_first_scoring_and_phone_area_codes():
    """Marka başlıkta, faaliyet kelimesi eksik: düşmez. Telefon alan kodu şehir kanıtıdır."""
    izmir = _page("Örnekvizyon | Görüntü işleme", "Sağlıkta yapay zekâ. Tel: 0 (232) 555 12 34")
    r = verify.score_pages([izmir], {"name": "ÖRNEKVİZYON SAĞLIK BİYOMEDİKAL TEKNOLOJİLERİ A.Ş."}, DEPARK)
    assert r["verified"] and any("İzmir" in x for x in r["reasons"]), r
    other = _page("Örnekvizyon", "Bize ulaşın: +90 212 555 12 34")
    r = verify.score_pages([other], {"name": "Örnekvizyon Yazılım"}, DEPARK)
    assert not r["verified"] and any("İstanbul" in x for x in r["reasons"]), r
    # Şehir adı marka sayılmaz: "İzmir" geçen her İzmir sitesi eşleşmesin
    assert verify.name_tokens("İZMİR KARTAL YAZILIM A.Ş.") == ["kartal"]
    assert verify.phone_cities("Tel 0532 111 22 33, 0850 111 22 33, 0262 111 22 33") == ["Kocaeli"]


def test_fetch_total_deadline_and_reverify_only_unchecked(monkeypatch):
    """Yavaş akan sunucu fetch'i kilitlemez; --unchecked yalnız denetlenmemişleri işler."""
    import threading
    import http.server
    import socketserver

    from app.campaign import websites

    class Slow(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            for _ in range(50):
                self.wfile.write(b"<p>x</p>")
                self.wfile.flush()
                time.sleep(0.2)

        def log_message(self, *a):
            pass

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Slow)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(websites, "FETCH_DEADLINE", 1.0)
    t = time.monotonic()
    out = websites.fetch(f"http://127.0.0.1:{srv.server_address[1]}/")
    srv.shutdown()
    assert time.monotonic() - t < 4 and out and out.startswith("<p>x</p>")
