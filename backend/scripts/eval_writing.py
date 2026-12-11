"""Yazım kalitesi değerlendirmesi: sahte kullanıcıyla gerçek sağlayıcıdan taslak üretir.

Geçici bir DATA_DIR'de tek kullanıcılı (LEGACY) bağlam kurar: sahte Hayat Belgesi
(Deniz Yılmaz, uydurma olgular), 3 uydurma firma, 1 uydurma ilan. Sağlayıcı
varsayılan olarak Claude komut satırı aracıdır. Hiçbir şey gönderilmez, gerçek
kişi verisi kullanılmaz.

Çalıştırma (gerçek sağlayıcı çağrısı yapar):
    cd backend && uv run python scripts/eval_writing.py
    uv run python scripts/eval_writing.py --type openai --mode cli --only outreach_tr
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

LIFE_DOC = """# Deniz Yılmaz
E-posta: deniz@example.com
Şehir: İzmir

## Eğitim
Bilgisayar Mühendisliği lisans, Örnek Üniversitesi, 2026 Haziran mezunu. Not ortalaması 3,12.

## Deneyim
Arka uç stajı, Pelikan Yazılım, 2025 Temmuz-Eylül, 3 ay.
- Python ve FastAPI ile stok sayım servisine 4 yeni uç ekledim.
- Yavaş çalışan bir PostgreSQL sorgusuna indeks ekleyerek süreyi 2,1 saniyeden 180 milisaniyeye indirdim.
- pytest ile 60 birim testi yazdım.

## Projeler
SeraNet: Raspberry Pi ve ESP8266 ile bir seradaki 6 sıcaklık ve nem sensörünü okuyan sistem. Veriler MQTT ile
sunucuya gidiyor, Grafana panelinde gösteriliyor. 4 aydır bir aile serasında çalışıyor.
OtobüsTahmin: İzmir'deki açık otobüs verisiyle durağa varış süresi tahmini. pandas ve scikit-learn,
ortalama hata 2,4 dakika. Kod GitHub'da.

## Beceriler
Python, FastAPI, PostgreSQL, Docker, Git, C ile temel gömülü programlama, MQTT, pandas.
İngilizce B2.
"""

COMPANIES = [
    {"name": "Yakamoz Otomasyon", "sector": "Endüstriyel IoT",
     "description": "Fabrikalar için sensör ağları ve makine izleme paneli geliştiriyor."},
    {"name": "Kırlangıç Bilişim", "sector": "Yazılım",
     "description": "Belediyeler için toplu taşıma ve yolcu bilgilendirme yazılımları."},
    {"name": "Sedir Veri Teknolojileri", "sector": "Veri analitiği",
     "description": "Perakende zincirlerine stok ve talep tahmini hizmeti veriyor."},
]
PARK = {"name": "Örnek Teknopark", "city": "İzmir"}

JOB = SimpleNamespace(
    id="eval-job-1", title="Junior Backend Geliştirici", company="Kırlangıç Bilişim",
    location="İzmir", remote="hibrit", salary="",
    description=("Toplu taşıma veri platformumuz için junior backend geliştirici arıyoruz. "
                 "Gereksinimler: Python, REST API geliştirme, PostgreSQL, temel Docker bilgisi. "
                 "Gerçek zamanlı veri akışlarıyla çalışmış olmak artıdır. Yeni mezunlar başvurabilir."),
)

OUTREACH_SYSTEM = {
    "tr": ("Bir teknoparktaki firmaya ilansız, kısa bir başvuru maili yazıyorsun. Gönderen kullanıcının "
           "kendisi. Türkçe, 60-120 kelime. Konu satırı firma, rol ve en güçlü gerçek olguyu taşısın. "
           "Firma bilgisiyle Hayat Belgesindeki bir olgu arasında tek somut bağ kur. Küçük ve net bir istek."),
    "en": ("You are writing a short unsolicited job email to a company in a technology park. The sender "
           "is the user. English, 60-120 words. The subject carries company, role and the strongest real "
           "fact. Link one fact from the Life Document to the given company info. Small, clear ask."),
}
MAIL_SCHEMA = {"type": "object", "required": ["subject", "body"],
               "properties": {"subject": {"type": "string"}, "body": {"type": "string"}}}


def setup(tmp: Path, ptype: str, mode: str, model: str | None) -> None:
    from app.config import settings
    from app.platform import tenancy

    tenancy.set_current(tenancy.LEGACY)
    settings.DATA_DIR = str(tmp)
    settings.DATABASE_URL = str(tmp / "eval.db")
    from app.platform.db import set_db_path

    set_db_path(str(tmp / "eval.db"))
    from app.knowledge.store import add_document

    add_document("hayat_belgesi.md", LIFE_DOC.encode("utf-8"))
    from app.ai.providers.base import TASKS
    from app.ai.providers.registry import get_registry

    reg = get_registry()
    rec = reg.add_record(ptype, mode, f"eval {ptype} {mode}", model)
    reg.set_routing({t: rec["id"] for t in TASKS})


def report(name: str, text: str, lang: str, subject: str = "", extra: str = "") -> None:
    from app.ai.style import check

    words = len(re.findall(r"\w+", text))
    issues = check(text, lang) + (check(subject, lang) if subject else [])
    print(f"\n===== {name} ({lang}) · {words} kelime =====")
    if subject:
        print(f"Konu: {subject}")
    print(text)
    if extra:
        print(f"-- {extra}")
    print("-- denetim:", "temiz" if not issues else "")
    for i in issues:
        print(f"   [{i.kind}] {i.match}")


async def outreach(lang: str, company: dict) -> None:
    from app.ai.grounding import finalize_text
    from app.ai.router import run_task
    from app.campaign import drafting

    ctx = drafting.company_info(company, PARK)
    if lang == "tr":
        profile = SimpleNamespace(
            name="Deniz Yılmaz", role="Junior Backend Geliştirici", current_company="",
            university="Örnek Üniversitesi", degree="Bilgisayar Mühendisliği", graduation_year="2026",
            email="deniz@example.com", phone="", github="", portfolio="", linkedin="",
            cities_office=["İzmir"], allow_remote=True, has_cv=True)
        try:
            subject, body, review = await drafting.write_one(company, PARK, profile, LIFE_DOC)
            report(f"outreach {company['name']}", body, lang, subject, f"inceleme: {review}")
            return
        except Exception as exc:  # noqa: BLE001
            print(f"(kampanya yolu çalışmadı: {type(exc).__name__}: {exc}; düz yola geçiliyor)")
    data = await run_task("outreach", OUTREACH_SYSTEM[lang], f"FİRMA:\n{ctx}\n\nDil: {lang}",
                          MAIL_SCHEMA, lang=lang, knowledge_query=ctx)
    data = data if isinstance(data, dict) else {}
    out = await finalize_text(data.get("body", ""), "outreach", lang, context=ctx)
    report(f"outreach {company['name']}", out["text"], lang, (data.get("subject") or "").strip(),
           f"passed={out['passed']}")


async def cover_letter() -> None:
    from app.apply.generate import generate_cover_letter

    text, removed = await generate_cover_letter(JOB, "tr", "Deniz Yılmaz")
    report("cover_letter", text, "tr", extra=f"çıkarılan cümle: {len(removed)}")


async def answers() -> None:
    from app.apply.generate import generate_answers

    out, removed = await generate_answers(JOB, "tr")
    for a in out:
        if a["answer"]:
            report(f"answers.{a['key']}", a["answer"], "tr", extra=a.get("question", ""))
    print(f"-- çıkarılan cümle: {len(removed)}")


async def main(args) -> None:
    runs = {
        "outreach_tr": lambda: asyncio.gather(*(outreach("tr", c) for c in COMPANIES)),
        "outreach_en": lambda: outreach("en", COMPANIES[0]),
        "cover_letter_tr": cover_letter,
        "answers_tr": answers,
    }
    for name, fn in runs.items():
        if args.only and name not in args.only:
            continue
        try:
            await fn()
        except Exception as exc:  # noqa: BLE001
            print(f"\n!!! {name} başarısız: {type(exc).__name__}: {exc}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--type", default="anthropic", help="sağlayıcı türü (anthropic, openai, gemini)")
    ap.add_argument("--mode", default="cli", help="sağlayıcı modu (cli, api)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--only", nargs="*", help="outreach_tr outreach_en cover_letter_tr answers_tr")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="tph_eval_") as d:
        setup(Path(d), a.type, a.mode, a.model)
        asyncio.run(main(a))
