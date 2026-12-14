"""Yapay zeka kokusu denetimi ve yeniden yazma döngüsü."""

from __future__ import annotations

from dataclasses import dataclass, field

from app.ai.style.checker import (StyleIssue, banned_patterns, check_style,  # noqa: F401
                                  find_overlap, style_rules)
from app.ai.style.examples import load_examples


@dataclass
class StyleReport:
    text: str
    passed: bool
    rounds: int = 0
    issues: list[dict] = field(default_factory=list)


def check(text: str, lang: str) -> list[StyleIssue]:
    """Örnek havuzuyla örtüşme ve few-shot sızıntısı dahil tam denetim."""
    from app.ai.style.fewshot import find_leak

    issues = check_style(text, lang, examples=load_examples())
    leak = find_leak(text, None)
    if leak:
        issues.append(StyleIssue("fewshot_leak", leak,
                                 f"Örnek metinden alınmış ifade ya da ad: '{leak}'"))
    return issues


async def enforce_style(text: str, lang: str, task: str, max_rounds: int = 2,
                        note: str = "") -> StyleReport:
    """Sorun varsa metni göreve atanmış sağlayıcıya yeniden yazdırır.
    `max_rounds` sonunda hâlâ sorun varsa passed=False döner. `note` verilirse (ör. "cümleler
    çıkarıldı, metin kesik") üslup sorunu olmasa da bir tur yazdırılır; ayrı bir çağrı türü yoktur."""
    from app.ai.router import run_task

    issues = check(text, lang)
    rounds = 0
    while (issues or (note and rounds == 0)) and rounds < max_rounds:
        rounds += 1
        listing = "\n".join([f"- {note}"] * bool(note and rounds == 1) + [f"- {i.message}" for i in issues])
        out = await run_task(
            task,
            "Aşağıdaki metni listelenen üslup sorunlarını gidererek yeniden yaz. Olguları, "
            "anlamı ve dili koru; yeni bilgi, sayı, ad ya da teknoloji ekleme. Aynı olguyu iki kez "
            "söyleme. İmza, ad, e-posta ya da telefon satırı yazma. Yalnızca yeni metni döndür.",
            f"SORUNLAR:\n{listing}\n\nMETİN:\n{text}", lang=lang)
        text = str(out).strip() or text
        issues = check(text, lang)
    return StyleReport(text=text, passed=not issues, rounds=rounds,
                       issues=[i.to_dict() for i in issues])
