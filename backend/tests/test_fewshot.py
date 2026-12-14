"""Few-shot örnekler, inceleme ölçütü ve genişletilmiş yasaklı kalıplar."""

import pytest

from app.ai import router
from app.ai.style import check, check_style
from app.ai.style.fewshot import (BAD, FEWSHOT_TASKS, GOOD, PREAMBLE, examples_block,
                                  find_leak, reviewer_rubric)


@pytest.fixture
def no_ctx(monkeypatch):
    monkeypatch.setattr(router, "_profile_text", lambda: "")
    monkeypatch.setattr(router, "_knowledge_context", lambda *a, **k: "")


@pytest.mark.parametrize("task", FEWSHOT_TASKS)
@pytest.mark.parametrize("lang", ["tr", "en"])
def test_examples_block_only_task_and_lang(task, lang):
    block = examples_block(task, lang)
    assert any(ln.endswith(PREAMBLE) for ln in block.splitlines()[:3])  # görev kuralı önde olabilir
    for ex in GOOD[task][lang]:
        assert ex.text in block
    assert BAD[task][lang].text in block
    other = "en" if lang == "tr" else "tr"
    for ex in GOOD[task][other]:
        assert ex.text not in block
    for t in FEWSHOT_TASKS:
        if t != task:
            for ex in GOOD[t][lang]:
                assert ex.text not in block
    assert len(block) < 4000


def test_examples_block_unknown_task():
    assert examples_block("evaluate", "tr") == ""


@pytest.mark.parametrize("task", ["outreach", "cover_letter", "answers"])
def test_build_system_includes_examples(no_ctx, task):
    sys = router.build_system(task, "görev", "istem", "tr")
    assert PREAMBLE in sys
    assert GOOD[task]["tr"][0].text in sys


@pytest.mark.parametrize("task", ["evaluate", "validate"])
def test_build_system_excludes_examples(no_ctx, task):
    assert PREAMBLE not in router.build_system(task, "görev", "istem", "tr")


@pytest.mark.parametrize("lang", ["tr", "en"])
def test_good_examples_pass_own_checks(lang):
    for task in FEWSHOT_TASKS:
        for ex in GOOD[task][lang]:
            for t in (ex.subject, ex.text):
                if t:
                    assert check_style(t, lang) == [], (task, t)


@pytest.mark.parametrize("lang", ["tr", "en"])
def test_bad_examples_caught(lang):
    for task in FEWSHOT_TASKS:
        assert check_style(BAD[task][lang].text, lang), task


@pytest.mark.parametrize("text,lang", [
    ("Merhaba, umarım iyisinizdir.", "tr"),
    ("İlanınız LinkedIn'de karşıma çıktı.", "tr"),
    ("Bünyenizde çalışmak isterim.", "tr"),
    ("Aranıza katılmak isterim.", "tr"),
    ("Firmanızı uzun süredir takip ediyorum.", "tr"),
    ("Vizyonunuzu çok beğeniyorum.", "tr"),
    ("Misyonunuz bana yakın.", "tr"),
    ("Başarınıza katkı sağlamak isterim.", "tr"),
    ("Kendimi çalışkan bir mühendis olarak görüyorum.", "tr"),
    ("I hope this email finds you well.", "en"),
    ("I came across your posting.", "en"),
    ("I am eager to contribute.", "en"),
    ("I would be a valuable asset.", "en"),
    ("Throughout my career, I have come to understand teamwork.", "en"),
    ("What drew me to this role is the scale.", "en"),
    ("I admire your innovative culture.", "en"),
    ("I look forward to the opportunity to discuss.", "en"),
])
def test_new_banned(text, lang):
    assert any(i.kind == "banned_phrase" for i in check_style(text, lang))


@pytest.mark.parametrize("text,lang", [
    ("Göreve gelince ilk iş test ortamını kurdum.", "tr"),
    ("Projede 3 kişiydik, ben sürücü tarafını yazdım.", "tr"),
    ("I built the API and wrote the tests.", "en"),
])
def test_plain_text_not_flagged(text, lang):
    assert check(text, lang) == []


def test_fewshot_leak_name():
    issues = check("Geçen yıl Poyraz Veri için rapor hazırladım.", "tr")
    assert any(i.kind == "fewshot_leak" for i in issues)


def test_fewshot_leak_overlap():
    # örnekle 6 kelimelik ortak dizi, özel ad yok
    text = "Sonunda okuma hatalarını haftada 40'tan 3'e indirdim."
    assert find_leak(text) is not None
    assert any(i.kind == "fewshot_leak" for i in check(text, "tr"))


@pytest.mark.parametrize("lang", ["tr", "en"])
def test_reviewer_rubric(lang):
    r = reviewer_rubric(lang)
    assert '"ok"' in r and '"issues"' in r and '"subject"' in r and '"body"' in r
    assert "30" in r
    assert ("Hayat Belgesi" if lang == "tr" else "Life Document") in r
