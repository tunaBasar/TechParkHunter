"""Yazım düzeltmeleri: tek imza, iletişim satırı temizliği, yakın-yinelenen cümle,
kesik metnin tek yeniden yazımı, ön yazı/cevaplarda inceleme çağrısı yok. Sahte sağlayıcı; ağ yok."""

import asyncio
from types import SimpleNamespace

import pytest

from app.ai import grounding
from app.ai.signature import sign, strip_signature
from app.ai.style import check_style
from app.ai.style.fewshot import FEWSHOT_TASKS, GOOD

NAME, EMAIL = "Deniz Yılmaz", "deniz@example.com"


# --- İmza ---------------------------------------------------------------------

def test_signature_dedup_and_name_added():
    body = "Merhaba,\n\nPython ile servis yazdım.\n\nCV'm ekte.\n\ndeniz@example.com\ndeniz@example.com"
    out = sign(body, name=NAME, email=EMAIL)
    assert out.count(EMAIL) == 1 and out.endswith(f"\n\n{NAME}\n{EMAIL}")
    assert "CV'm ekte." in out


def test_signature_phone_only_if_given():
    assert sign("Merhaba.", name=NAME, email=EMAIL).endswith(f"{NAME}\n{EMAIL}")
    assert sign("Merhaba.", name=NAME, email=EMAIL, phone="+90 555 000 00 00").endswith(
        f"{NAME}\n{EMAIL}\n+90 555 000 00 00")


def test_model_contact_lines_stripped():
    body = ("Merhaba,\n\nFastAPI ile 4 uç ekledim.\n\nKısa bir görüşme isterim. "
            "Bana deniz@example.com adresinden ulaşabilirsiniz.\n\nSaygılarımla,\nDeniz Yılmaz\n"
            "Tel: 0555 000 00 00\nhttps://github.com/deniz-ornek")
    b, closing = strip_signature(body, NAME)
    assert b == "Merhaba,\n\nFastAPI ile 4 uç ekledim.\n\nKısa bir görüşme isterim."
    assert "@" not in b and "0555" not in b and "github" not in b and NAME not in b
    assert closing == "Saygılarımla,"
    signed = sign(body, name=NAME, email=EMAIL, lang="tr", closing="")
    assert signed.endswith(f"Saygılarımla,\n{NAME}\n{EMAIL}") and signed.count(EMAIL) == 1


def test_body_lines_kept():
    body = "Merhaba,\n\nOtobüsTahmin projesini yaptım.\nKod GitHub'da"
    assert strip_signature(body, NAME)[0] == body


def test_campaign_write_one_single_signature(monkeypatch):
    from app.campaign import drafting

    async def rt(task, system, prompt, schema=None, **kw):
        if task == "outreach":
            assert "YAZMA" in system  # model imza yazmaz
            return {"subject": "Konu", "body": "Merhaba,\n\nPython ile servis yazdım.\n\ndeniz@example.com\n"
                                              "deniz@example.com"}
        return {"ok": True, "issues": []}

    async def fin(text, ctx):
        assert "@" not in text
        return text

    monkeypatch.setattr(drafting, "run_task", rt)
    monkeypatch.setattr(drafting, "finalize", fin)
    monkeypatch.setattr(drafting, "writer_prompt", lambda c, p, pr: "FİRMA: Firma A")
    profile = SimpleNamespace(name=NAME, email=EMAIL, phone="", role="Backend", has_cv=True)
    subject, body, review = asyncio.run(drafting.write_one({"name": "Firma A"}, {"name": "Park"}, profile, ""))
    assert body == f"Merhaba,\n\nPython ile servis yazdım.\n\n{NAME}\n{EMAIL}"


# --- Yakın-yinelenen cümle -------------------------------------------------------

def test_near_duplicate_dropped_distinct_kept():
    text = ("Pelikan Yazılım'da 3 ay arka uç stajı yaptım. Python ve FastAPI ile 4 yeni uç ekledim. "
            "Pelikan Yazılım'da 3 aylık arka uç stajı yaptım. Ayrıca pytest ile 60 birim testi yazdım.")
    out, dups = grounding.dedupe_sentences(text)
    assert len(dups) == 1 and "3 aylık" in dups[0]
    assert "4 yeni uç" in out and "60 birim" in out and out.count("Pelikan") == 1


def test_distinct_sentences_all_kept():
    text = ("SeraNet ile 6 sensörü okuyorum. Veriler MQTT ile sunucuya gidiyor. "
            "OtobüsTahmin ile varış süresi tahmini yaptım.")
    out, dups = grounding.dedupe_sentences(text)
    assert dups == [] and out == text


# --- Kesik metnin tek yeniden yazımı ------------------------------------------------

class FakeAI:
    """Sahte sağlayıcı: tüm çağrıları sayar; yeniden yazım enforce_style döngüsünden gelir."""

    def __init__(self, rewrite: str):
        self.rewrite = rewrite
        self.reflows = 0
        self.calls: list[str] = []

    async def __call__(self, task, system, prompt, schema=None, **kw):
        self.calls.append(task)
        if schema is grounding.REWRITE_SCHEMA:
            return {"rewrites": []}
        if grounding.REFLOW_NOTE in prompt:
            self.reflows += 1
            return self.rewrite
        raise AssertionError(system[:60])


def _fake_checks(monkeypatch, bad_marker="UYDURMA"):
    async def check(text, corpus_text=None, context=""):
        out = []
        for i, s in enumerate(grounding.split_sentences(text)):
            c = grounding.SentenceCheck(index=i, text=s.text)
            c.verdict = "unsupported" if bad_marker in s.text else "supported"
            out.append(c)
        return out

    monkeypatch.setattr(grounding, "check_grounding", check)


def test_three_dropped_triggers_single_rewrite_without_new_facts(monkeypatch):
    from app.ai import router

    _fake_checks(monkeypatch)
    ai = FakeAI("FastAPI ile 4 uç ekledim ve 60 test yazdım. UYDURMA Google'da çalıştım.")
    monkeypatch.setattr(router, "run_task", ai)
    text = "FastAPI ile 4 uç ekledim. UYDURMA bir. UYDURMA iki. UYDURMA üç. 60 test yazdım."
    out = asyncio.run(grounding.finalize_text(text, "cover_letter", "tr", corpus_text="x"))
    assert ai.reflows == 1
    assert out["text"] == "FastAPI ile 4 uç ekledim ve 60 test yazdım."
    assert "Google" not in out["text"] and out["grounding"]["reflowed"] and not out["passed"]
    # ilk tur düzeltme (1) + tek yeniden yazım (1); ikinci turda düzeltme çağrısı yok
    assert len(ai.calls) == 2


def test_no_rewrite_when_few_dropped(monkeypatch):
    from app.ai import router

    _fake_checks(monkeypatch)
    ai = FakeAI("x")
    monkeypatch.setattr(router, "run_task", ai)
    out = asyncio.run(grounding.finalize_text("Kısa bir cümle yazdım. UYDURMA bir.", "answers", "tr",
                                              corpus_text="x"))
    assert ai.reflows == 0 and out["text"] == "Kısa bir cümle yazdım."


def test_finalize_dedupes_near_duplicate(monkeypatch):
    from app.ai import router

    _fake_checks(monkeypatch)
    ai = FakeAI("x")
    monkeypatch.setattr(router, "run_task", ai)
    text = ("Pelikan Yazılım'da 3 ay arka uç stajı yaptım. Python ile 4 yeni uç ekledim. "
            "Pelikan Yazılım'da 3 aylık arka uç stajı yaptım.")
    out = asyncio.run(grounding.finalize_text(text, "outreach", "tr", corpus_text="x"))
    assert out["text"].count("Pelikan") == 1 and "4 yeni uç" in out["text"]
    assert len(out["style"]["duplicates"]) == 1 and ai.reflows == 0


# --- Ön yazı ve form cevaplarında inceleme çağrısı yok ---------------------------------

JOB = SimpleNamespace(title="Junior Backend", company="Firma B", location="İzmir", remote="", salary="",
                      description="Python ve PostgreSQL arıyoruz.")


def _gen_env(monkeypatch):
    from app.apply import generate

    calls = []

    async def rt(task, system, prompt, schema=None, **kw):
        calls.append({"task": task, "system": system, "prompt": prompt})
        if task == "cover_letter":
            return "Merhaba,\n\nPython ile servis yazdım.\n\nSaygılarımla,\nDeniz Yılmaz\ndeniz@example.com"
        if task == "answers":
            return {"answers": [{"key": "why_company", "question": "Neden?", "answer": "Python seviyorum."}]}
        raise AssertionError(task)

    async def fin(text, kind, lang, context="", corpus_text=None):
        return {"text": text, "grounding": {"removed": []}, "style": {"dropped": []}, "passed": True}

    monkeypatch.setattr(generate, "run_task", rt)
    monkeypatch.setattr(grounding, "finalize_text", fin)
    monkeypatch.setattr(generate, "_corpus", lambda: "")
    monkeypatch.setattr("app.ai.signature.applicant_contact",
                        lambda n="": {"name": n, "email": EMAIL, "phone": ""})
    return generate, calls


def test_cover_letter_no_review_call_single_signature(monkeypatch):
    generate, calls = _gen_env(monkeypatch)
    out, _ = asyncio.run(generate.generate_cover_letter(JOB, "tr", NAME))
    assert [c["task"] for c in calls] == ["cover_letter"]
    assert "YAZMA" in calls[0]["system"]
    assert out.endswith(f"Saygılarımla,\n{NAME}\n{EMAIL}") and out.count(NAME) == 1 and out.count(EMAIL) == 1


def test_answers_no_extra_call(monkeypatch):
    generate, calls = _gen_env(monkeypatch)
    asyncio.run(generate.generate_answers(JOB, "tr"))
    assert [c["task"] for c in calls] == ["answers"]


# --- Few-shot örnekleri yeni kurallarla temiz ------------------------------------------

@pytest.mark.parametrize("lang", ["tr", "en"])
def test_fewshot_good_examples_clean_under_new_rules(lang):
    for task in FEWSHOT_TASKS:
        for ex in GOOD[task][lang]:
            assert check_style(ex.text, lang) == [], (task, ex.text[:40])
            assert strip_signature(ex.text)[0] == ex.text.rstrip(), "örnekte imza/iletişim satırı var"
            assert "@" not in ex.text
            assert grounding.dedupe_sentences(ex.text)[1] == []


def test_vague_gap_sentence_flagged():
    assert check_style("Eksiklerim de var. Bunları iş başında öğreneceğim.", "tr")
    assert check_style("I have some gaps.", "en")
    assert not check_style("Büyük bir ekipte kod incelemesi yapmadım, bunu öğrenmem gerekecek.", "tr")


def test_reviewer_rubric_first_sentence_and_cover():
    from app.ai.style.fewshot import reviewer_rubric

    assert "İlk cümle" in reviewer_rubric("tr") and "first sentence" in reviewer_rubric("en").lower()
    assert "150-250" in reviewer_rubric("tr", "cover_letter") and "150-250" in reviewer_rubric("en", "cover_letter")


def test_english_outreach_prompt_first_sentence_rule():
    from app.ai.style.fewshot import examples_block

    en = examples_block("outreach", "en").lower()
    assert "first sentence says who you are and which role" in en
    assert "İlk cümlede kim olduğunu ve hangi rolü" in examples_block("outreach", "tr")
    assert "doğrudan yanıtlar" in examples_block("answers", "tr")
