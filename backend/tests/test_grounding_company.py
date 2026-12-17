"""Firma ürün/marka adları firma bilgisine karşı denetlenir (2026-12-17). Kişi sahte: Deniz Yılmaz."""

from __future__ import annotations

import pytest

from app.ai.grounding import Corpus, deterministic_check, finalize_text_code
from app.campaign import sites

LIFE = "Deniz Yılmaz. Python ve FastAPI ile projeler geliştirdim. Gönüllü Kod Kulübü 2021."
COMPANY = ("Firma: Infleks\nFaaliyet: AppSuite belediye yazılımı, Wis Budget ve Wis Analyzer, Ops Hub, "
           "Claude ve Cursor için MCP bağlayıcısı. Oracle APEX üzerinde ERP, depo ve teknik servis "
           "modülleri. İzmir Ar-Ge ekibi, Menderes ofisi.\nHakkımızda: Infleks ürünleri.")
CORPUS = Corpus(LIFE)

SENTENCES = [
    "Infleks ürünlerinizi ve İzmir'deki Ar-Ge ekibinizi gördüm.",
    "Ops Hub'ı ve Claude ile Cursor için yaptığınız MCP bağlayıcısını görünce yazmak istedim.",
    "Wis Budget'ın ERP'ye bağlı bütçeleme tarafını ve Wis Analyzer'ı gördüm.",
    "Belediyeler için yaptığınız AppSuite'i inceledim.",
    "Oracle APEX üzerinde kurduğunuz ERP, depo ve teknik servis modüllerini gördüm.",
    "İzmir'deyim, Menderes'teki ofisinize gelebilirim.",
]


@pytest.mark.parametrize("s", SENTENCES)
def test_company_sentences_not_hard(s):
    hard, _soft, _t = deterministic_check(s, CORPUS, "", COMPANY)
    assert hard == []


def test_finalize_keeps_company_sentences():
    out = finalize_text_code(" ".join(SENTENCES), "tr", "", LIFE, COMPANY)
    assert out["grounding"]["removed"] == []
    for s in SENTENCES:
        assert s in out["text"]


def test_unknown_product_is_soft_only():
    s = "Zorlu Ürün Paneli'ni sitenizde gördüm."
    hard, soft, _ = deterministic_check(s, CORPUS, "", COMPANY)
    assert hard == [] and any(x.startswith("Firma bilgisinde doğrulanamadı") for x in soft)
    out = finalize_text_code(s, "tr", "", LIFE, COMPANY)
    assert s in out["text"] and out["unverified"][0]["text"] == s


def test_candidate_claim_about_company_tech_is_hard():
    hard, _s, _t = deterministic_check("Oracle APEX ile projeler geliştirdim.", CORPUS, "", COMPANY)
    assert any("Hayat Belgesinde yok" in h for h in hard)


def test_whitelist():
    assert deterministic_check("Ar-Ge ve ERP projelerinizi gördüm.", CORPUS, "", "")[0] == []


def test_google_still_hard():
    hard, _s, _t = deterministic_check("Google'da çalıştım.", CORPUS, "", COMPANY)
    assert hard


# --- sites ---

@pytest.fixture
def userdb(tmp_path):
    from app.platform import db
    db.set_db_path(str(tmp_path / "u.db"))
    yield
    db.set_db_path(None)


def _public(monkeypatch):
    monkeypatch.setattr(sites.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))])


def test_site_text_cache_and_ttl(userdb, monkeypatch):
    _public(monkeypatch)
    calls = []

    def fake(url):
        calls.append(url)
        return "<html><body><main><p>AppSuite belediye yazılımı</p></main></body></html>"

    co = {"id": "c1", "website": "https://example.com"}
    t = sites.site_text(co, fake)
    assert "AppSuite" in t and len(t) <= 6000
    sites.site_text(co, fake)
    assert len(calls) == 1
    from app.platform import db
    with db.connect() as c:
        c.execute("UPDATE company_site_cache SET fetched_at='2000-01-01T00:00:00+00:00'")
    sites.site_text(co, fake)
    assert len(calls) == 2


def test_failure_cached_one_day(userdb, monkeypatch):
    _public(monkeypatch)
    calls = []
    co = {"id": "c2", "website": "https://example.com"}
    assert sites.site_text(co, lambda u: calls.append(u)) == ""
    sites.site_text(co, lambda u: calls.append(u))
    assert len(calls) == 1


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.1"])
def test_ssrf_rejected(userdb, monkeypatch, ip):
    monkeypatch.setattr(sites.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (ip, 0))])
    called = []
    assert sites.site_text({"id": "c3", "website": "http://x.example"}, lambda u: called.append(u)) == ""
    assert not called


def test_non_http_rejected(userdb, monkeypatch):
    _public(monkeypatch)
    assert sites.site_text({"id": "c4", "website": "file:///etc/passwd"}, lambda u: "x") == ""


def test_company_info(userdb, monkeypatch):
    _public(monkeypatch)
    info = sites.company_info({"id": "c5", "name": "Infleks", "description": "Yazılım",
                               "website": "https://example.com"}, None,
                              lambda u: "<body><main>Wis Budget</main></body>")
    assert info.startswith("Firma: Infleks") and "Web sitesi metni:" in info


# --- gözlem fiili ve sitenin tüm görünür metni (2026-12-17, kullanıcı geri bildirimi) ---------------

def test_seen_product_sentence_is_about_company():
    from app.ai.grounding import Corpus, deterministic_check

    corpus = Corpus("Deniz Yılmaz. Python ve FastAPI ile REST servisleri geliştirdim.")
    s = "Wis Budget'ın ERP'ye bağlı bütçeleme tarafını ve Wis Analyzer'ı gördüm."
    hard, soft, _ = deterministic_check(s, corpus, "", "Firma: Örnek\nÜrünler: Wis Budget, Wis Analyzer")
    assert hard == [] and soft == []
    hard, soft, _ = deterministic_check(s, corpus, "", "Firma: Örnek")
    assert hard == [] and any("doğrulanamadı" in x for x in soft)  # silinmez, uyarı olur
    hard, _, _ = deterministic_check("Wis Budget'ı ben geliştirdim.", corpus, "",
                                     "Firma: Örnek\nÜrünler: Wis Budget")
    assert hard  # aday firmanın ürününü kendine yazamaz


def test_visible_text_keeps_menu_meta_and_alt_but_not_scripts():
    from app.campaign.sites import visible_text

    html = ('<html><head><meta name="description" content="Bütçe yazılımları"><script>var x="Gizli";</script>'
            '<style>.a{}</style></head><body><nav><a href="/b">Wis Budget</a></nav>'
            '<main><p>Hakkımızda</p><img alt="Wis Analyzer ekranı"></main><footer>OSB Ar-Ge</footer></body></html>')
    t = visible_text(html)
    for part in ("Bütçe yazılımları", "Wis Budget", "Hakkımızda", "Wis Analyzer ekranı", "OSB Ar-Ge"):
        assert part in t, part
    assert "Gizli" not in t and ".a{}" not in t


def test_generic_org_word_ok_in_candidate_sentence_but_tech_still_checked():
    from app.ai.grounding import Corpus, deterministic_check

    corpus = Corpus("Deniz Yılmaz. Örnekşehir Üniversitesi Bilgisayar Mühendisliği. Python geliştirdim.")
    hard, _, _ = deterministic_check("Örnekşehir Üniversitesi'nden mezun oluyorum, Teknokent'i zaten biliyorum.",
                                     corpus, "", "")
    assert hard == []
    hard, _, _ = deterministic_check("IoT projeleri geliştirdim.", corpus, "", "")
    assert hard  # aday iddiasında teknoloji Hayat Belgesine karşı denetlenir
