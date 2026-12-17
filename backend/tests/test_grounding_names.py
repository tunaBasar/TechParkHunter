"""Kod denetiminde özel ad yanlış alarmları (2026-12-17): cümle başındaki çekimli kelime
("İsterseniz"), takvim kelimesi ("Salı"), yer adı ("Ankara") ve hitap ("Yusuf Bey") Hayat
Belgesinde olmayan ad sayılıp cümle silinmesin; uydurma kurum, okul ve proje adları yine yakalansın.
Kişi sahte: Deniz Yılmaz."""

from __future__ import annotations

import pytest

from app.ai.grounding import Corpus, deterministic_check, finalize_text_code, inflected_word

LIFE = ("Deniz Yılmaz. Bilgisayar mühendisliği mezunu. Python, FastAPI ve PostgreSQL ile projeler "
        "geliştirdim. Gönüllü Kod Kulübü 2021.")
CTX = "Firma: Örnek Yazılım A.Ş.\nTeknopark: ODTÜ Teknokent\nŞehir: Ankara\nYazılım geliştirme"
CORPUS = Corpus(LIFE)

NOT_CLAIMS = [
    "Merhaba Yusuf Bey,",
    "Yusuf Bey merhaba,",
    "Sayın Yusuf Kaya,",
    "Değerli Ayşe Hanım,",
    "Dear Mr. Smith,",
    "İsterseniz Salı günü kısa bir görüşme yapabiliriz.",
    "İsterseniz kısa bir görüşme yapabiliriz.",
    "Önümüzdeki Pazartesi müsaitim.",
    "Ankara'daki ekibinize katılmak isterim.",
    "Ekibinizin Ankara ofisinde çalışmak isterim.",
    "Özellikle Ankara'daki projeleriniz ilgimi çekiyor.",
    "Şirketinizin İzmir ve İstanbul ofisleri var.",
    "Türkiye'de yaşıyorum ve Almanya'ya taşınmaya açığım.",
    "Örnek Yazılım'ın projeleri ilgimi çekti.",
    "Kolay gelsin, ben Deniz.",
]
CLAIMS = [
    "Google'da çalıştım.",
    "Kuzey Yazılım'da staj yaptım.",
    "Kuzey Yazılım bünyesinde çalıştım.",
    "Ankara Üniversitesi'nden mezun oldum.",
    "İstanbul Teknik Üniversitesi'nde okudum.",
    "Kuzey Akademi'de eğitim gördüm.",
    "Orta Doğu Teknik Üniversitesi mezunuyum.",
    "Mavi Kaplan projesini yönettim.",
    "Yusuf Kaya ile Acme projesinde çalıştık.",
]


@pytest.mark.parametrize("sentence", NOT_CLAIMS)
def test_names_that_are_not_claims_pass(sentence):
    hard, _soft, _terms = deterministic_check(sentence, CORPUS, CTX)
    assert hard == [], hard


@pytest.mark.parametrize("sentence", CLAIMS)
def test_invented_organizations_still_caught(sentence):
    hard, _soft, _terms = deterministic_check(sentence, CORPUS, CTX)
    assert any(h.startswith("Ad Hayat Belgesinde yok") for h in hard), (sentence, hard)


def test_inflected_word():
    for w in ("İsterseniz", "Ekibinizin", "Şirketinizde", "Önümüzdeki", "Ofisinizdeki"):
        assert inflected_word(w), w
    for w in ("Deniz", "Yusuf", "Kuzey", "Ankara", "Aselsan", "Teknokent"):
        assert not inflected_word(w), w


def test_reported_draft_keeps_every_sentence():
    body = ("Merhaba Yusuf Bey,\n\nPython ve FastAPI ile projeler geliştirdim. Ankara'daki ekibinize "
            "katkı sunmak isterim. İsterseniz Salı günü kısa bir görüşme yapabiliriz.\n\n"
            "Google'da 5 milyon kullanıcılı sistemi yönettim.")
    res = finalize_text_code(body, "tr", CTX, corpus_text=LIFE)
    removed = [r["text"] for r in res["grounding"]["removed"]]
    assert removed == ["Google'da 5 milyon kullanıcılı sistemi yönettim."]
    for kept in ("Yusuf Bey", "Ankara'daki ekibinize", "İsterseniz Salı"):
        assert kept in res["text"], kept
