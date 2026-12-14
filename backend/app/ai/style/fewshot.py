"""Yazım görevleri için özgün few-shot örnekler ve bağımsız inceleme ölçütü.

Örneklerin hepsi bu repo için yazıldı; web metni kopyalanmadı. Kişi sahte
(Deniz Yılmaz, deniz@example.com), firmalar ve projeler uydurma. İlkeler
koordinatörün 2025-2026 işe alımcı rehberleri taramasından alındı (outreach
80 kelime civarı, konu satırı firma + rol + en güçlü olgu, şablon açılış ve
kapanışlar, "proven track record" türü kalıplar, düşünceli deneme tonu, firmaya
genel övgü, tek tip olumlu ton, her firmaya aynı metin). Yalnız ilke alındı,
metin alınmadı. Taranan rehberler:
- https://www.theantijobboard.com/guides/how-to-cold-email-for-a-job
- https://applygoat.com/blogs/the-12-phrases-that-instantly-mark-a-cover-letter-as-ai-written-and-their-replacements
- https://applygoat.com/blogs/does-my-cover-letter-sound-ai-written-15-red-flags-and-how-a
- https://coverlettercopilot.ai/blog/are-ai-cover-letters-detectable-by-recruiters
- https://www.job200.com/blog/how-to-humanize-ai-generated-cover-letters-so-they-sound-authentic
- https://humangpt.io/humanize-cover-letter

Dışa açık: `examples_block(task, lang)`, `reviewer_rubric(lang)`,
`all_examples(lang)`, `LEAK_NAMES`, `find_leak(text, lang)`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

FEWSHOT_TASKS = ("outreach", "cover_letter", "answers")

PREAMBLE = ("Bu örnekler başka bir kişiye ait. Olgularını, firma adlarını, cümlelerini kullanma. "
            "Yalnız uzunluk, ton ve yapıyı al.")


@dataclass(frozen=True)
class Example:
    text: str
    subject: str = ""
    question: str = ""


@dataclass(frozen=True)
class BadExample:
    text: str
    why: str
    subject: str = ""
    question: str = ""


# Örneklere özgü uydurma özel adlar. Çıktıda görünürlerse model örnekten kopyalamıştır.
LEAK_NAMES = [
    "Kızılçam Elektronik", "Poyraz Veri", "Tarçın Yazılım", "Lodosoft", "Ardıç Analitik",
    "Halcyon Embedded", "Brightmoor Analytics", "Nordwell Labs", "Quillfield",
    "Sayaçİzi", "Kumrubot", "TrailLog", "ParkSense", "Mercan Lojistik",
]

GOOD: dict[str, dict[str, list[Example]]] = {
    "outreach": {
        "tr": [
            Example(
                subject="Kızılçam Elektronik için gömülü yazılım stajı: STM32 ile sayaç okuma projesi",
                text=(
                    "Merhaba,\n\n"
                    "Elektrik-Elektronik Mühendisliği 3. sınıftayım ve bu yaz Kızılçam Elektronik'te "
                    "gömülü yazılım stajı yapmak istiyorum.\n\n"
                    "Bitirme öncesi projem Sayaçİzi, STM32 üzerinde Modbus ile 12 elektrik sayacını "
                    "okuyup verileri SD karta yazıyor. Kesmeleri ve DMA'yı kendim ayarladım, "
                    "okuma hatalarını haftada 40'tan 3'e indirdim.\n\n"
                    "Sitenizde enerji izleme kartları yaptığınızı gördüm. Benzer bir kartla "
                    "uğraştığım için test ve sürücü tarafında işinize yarayabilirim.\n\n"
                    "CV'm ekte. Uygunsa 15 dakikalık bir görüşme isterim."),
            ),
            Example(
                subject="Poyraz Veri, yeni mezun veri analisti: 2 milyon satırlık satış verisi temizleme",
                text=(
                    "Merhaba,\n\n"
                    "Haziranda İstatistik bölümünden mezun oldum, Poyraz Veri'de veri analisti olarak "
                    "çalışmak istiyorum. Açık bir ilanınızı bulamadım, o yüzden doğrudan yazıyorum.\n\n"
                    "Son dönem projemde bir zincir mağazanın 2 milyon satırlık satış verisini pandas "
                    "ile temizledim ve haftalık talep tahmini kurdum. Hata payı önceki yönteme göre "
                    "yüzde 18 düştü.\n\n"
                    "Perakende müşterilerinize raporlama yaptığınızı okudum, en çok bu tarafta "
                    "katkım olur.\n\n"
                    "CV'mi ekledim. Bir ön görüşme mümkün mü?"),
            ),
            Example(
                subject="Tarçın Yazılım, junior backend: FastAPI ile randevu servisi",
                text=(
                    "Merhaba,\n\n"
                    "Bir yıldır Python ile backend yazıyorum ve Tarçın Yazılım'da junior backend "
                    "geliştirici olarak yer almak istiyorum.\n\n"
                    "Serbest çalıştığım bir klinik için FastAPI ve PostgreSQL ile randevu servisi "
                    "kurdum. Günde yaklaşık 300 randevu bu servisten geçiyor.\n\n"
                    "İlan yok, biliyorum. Yine de ekibiniz büyürse aklınızda olmak isterim."),
            ),
        ],
        "en": [
            Example(
                subject="Halcyon Embedded, firmware internship: CAN logger on an ESP32",
                text=(
                    "Hi,\n\n"
                    "I'm a third-year electrical engineering student and I'd like to intern on "
                    "the firmware team at Halcyon Embedded this summer.\n\n"
                    "My last project, TrailLog, is a CAN bus logger on an ESP32 that records "
                    "data from a small electric cart. I wrote the driver and the ring buffer, "
                    "and it now runs for 6 hours without dropping frames.\n\n"
                    "Your site lists motor controllers for light vehicles, which is close to "
                    "what I built.\n\n"
                    "My CV is attached. Would a short call next week work?"),
            ),
            Example(
                subject="Brightmoor Analytics, junior data role: churn model for a gym chain",
                text=(
                    "Hi,\n\n"
                    "I graduated in statistics this June and I'm looking for a junior data "
                    "analyst role. I didn't see an opening at Brightmoor Analytics, so I'm "
                    "writing directly.\n\n"
                    "For a gym chain with 9 branches I built a churn model in Python. They used "
                    "it to pick 400 members for a call campaign, and cancellations in that group "
                    "fell by about a fifth.\n\n"
                    "You mention retail and fitness clients, so this may be relevant.\n\n"
                    "CV attached. If there's someone better to ask, a name would help too."),
            ),
        ],
    },
    "cover_letter": {
        "tr": [
            Example(
                text=(
                    "Merhaba,\n\n"
                    "Lodosoft'un Junior Mobil Geliştirici ilanına başvuruyorum. İlanda React Native "
                    "ve çevrimdışı çalışma deneyimi isteniyor. İkisini de son projemde kullandım.\n\n"
                    "ParkSense, üniversite otoparkındaki boş yerleri gösteren bir mobil uygulama. "
                    "React Native ile yazdım, bağlantı koptuğunda veriyi cihazda tutup sonra "
                    "eşitliyor. Kampüste 1.200 kişi kullanıyor, mağaza puanı 4,6.\n\n"
                    "İlandaki ikinci madde test yazmak. Projede Jest ile 140 test var ve her "
                    "birleştirme isteğinde çalışıyor. Bunu kurmak ilk başta işi yavaşlattı, sonra "
                    "hata bildirimleri belirgin biçimde azaldı.\n\n"
                    "Büyük bir ekipte kod incelemesi sürecinde hiç çalışmadım, bunu iş başında "
                    "öğrenmem gerekecek.\n\n"
                    "Uygun görürseniz bir görüşmede projeyi ekranda gösterebilirim."),
            ),
            Example(
                text=(
                    "Merhaba,\n\n"
                    "Ardıç Analitik'teki Veri Mühendisi Stajyeri ilanı için yazıyorum. İlanda SQL, "
                    "Airflow ve veri kalitesi kontrolleri öne çıkıyor.\n\n"
                    "Bölümdeki araştırma grubunda hava kalitesi sensörlerinden gelen veriyi her "
                    "gece toplayan bir Airflow akışı kurdum. Akış 30 istasyondan veri çekiyor, "
                    "eksik ölçümleri işaretliyor ve sonucu PostgreSQL'e yazıyor. Kurulumdan önce "
                    "bu iş elle yapılıyordu ve haftada bir gün sürüyordu.\n\n"
                    "SQL tarafında en çok pencere fonksiyonlarıyla çalıştım. Airflow'u ise yalnız "
                    "tek makinede kullandım, dağıtık kurulumu bilmiyorum.\n\n"
                    "Staj dönemim temmuz ve ağustos. Akışın kodunu görmek isterseniz paylaşırım."),
            ),
        ],
        "en": [
            Example(
                text=(
                    "Hello,\n\n"
                    "I'm applying for the Junior Backend Developer role at Nordwell Labs. The "
                    "posting asks for Go, PostgreSQL and some experience with message queues.\n\n"
                    "At my internship I wrote a Go service that reads order events from RabbitMQ "
                    "and writes invoices to PostgreSQL. It handles around 5,000 events a day. "
                    "The hardest part was retries: I added an idempotency key after we found "
                    "duplicate invoices in the first week.\n\n"
                    "I have less experience with the second thing you list, Kubernetes. I've "
                    "deployed to it with existing charts but never written one.\n\n"
                    "I'm available from September and can walk through the service code in an "
                    "interview."),
            ),
            Example(
                text=(
                    "Hello,\n\n"
                    "This is my application for the Data Analyst Intern position at Quillfield. "
                    "You ask for SQL, a BI tool and clear written summaries.\n\n"
                    "For a student club with 800 members I moved event sign-ups from spreadsheets "
                    "into a small database and built a Power BI report on attendance. The club "
                    "now plans events from it instead of guessing.\n\n"
                    "I write a one-page summary for each report. Two of them are on my GitHub if "
                    "you'd like to see how I explain numbers to people who don't work with data.\n\n"
                    "I can start in June."),
            ),
        ],
    },
    "answers": {
        "tr": [
            Example(
                question="Neden bu pozisyona başvuruyorsunuz?",
                text=("Son iki yılda yaptığım projelerin çoğu gömülü tarafta ve ilandaki STM32 ile "
                      "RTOS işi bunlara en yakın olan. Bir ürün ekibinde, sahaya giden kod "
                      "yazmak istiyorum."),
            ),
            Example(
                question="Zorlandığınız bir teknik problemi anlatın.",
                text=("Kumrubot adlı hava durumu botumda istekler bazen iki kez işleniyordu. Logları "
                      "inceleyince yeniden deneme sırasında aynı mesajın tekrar geldiğini gördüm. "
                      "Her mesaja kimlik ekleyip işlenenleri sakladım, sorun bitti."),
            ),
            Example(
                question="Maaş beklentiniz nedir?",
                text="Görüşmede pozisyonun kapsamını konuştuktan sonra net bir rakam verebilirim.",
            ),
        ],
        "en": [
            Example(
                question="Why do you want this role?",
                text=("Most of my recent work is backend services in Go, and this role is mostly "
                      "that. I also want to work somewhere with code review, which I haven't had "
                      "on solo projects."),
            ),
            Example(
                question="Describe a project you are proud of.",
                text=("A shipment tracker for Mercan Lojistik during my internship. I replaced a "
                      "nightly CSV import with a small API, so drivers' updates appear within a "
                      "minute instead of the next morning."),
            ),
        ],
    },
}

BAD: dict[str, dict[str, BadExample]] = {
    "outreach": {
        "tr": BadExample(
            subject="Staj Başvurusu Hk.",
            text=("Merhaba, umarım iyisinizdir. Firmanızı uzun süredir takip ediyorum, vizyonunuz "
                  "ve misyonunuz bana çok ilham verici geliyor. Kendimi hızlı öğrenen ve takım "
                  "oyuncusu biri olarak görüyorum. Bünyenizde yer alıp başarınıza katkı sağlamak "
                  "isterim. Geri dönüşünüzü bekliyorum."),
            why=("Firmaya genel övgü, hiç somut olgu yok, her firmaya aynen gider, konu satırı "
                 "bilgi vermiyor, şablon açılış ve kapanış."),
        ),
        "en": BadExample(
            subject="Internship Inquiry",
            text=("I hope this email finds you well. I came across your company and I admire "
                  "your innovative culture and mission. As a passionate and results-driven "
                  "student, I am eager to contribute to your team. Looking forward to hearing "
                  "from you."),
            why=("Template opening and closing, praise with no specific fact, adjectives instead "
                 "of evidence, the same text could go to any company."),
        ),
    },
    "cover_letter": {
        "tr": BadExample(
            text=("Sayın Yetkili, ilanınızı büyük bir heyecanla gördüm. Kariyer yolculuğumda "
                  "edindiğim deneyimlerle dinamik ekibinize değer katacağıma inanıyorum. Sonuç "
                  "odaklı ve detay odaklı biriyim. Değerli vaktiniz için teşekkür ederim."),
            why="İlandaki hiçbir gereksinim bir olguyla eşleşmiyor, cümlelerin hepsi klişe.",
        ),
        "en": BadExample(
            text=("I am writing to express my interest in this role. Throughout my career, I "
                  "have come to understand the value of collaboration. With a proven track "
                  "record and a unique blend of skills, I thrive in fast-paced environments and "
                  "would be a valuable asset. I look forward to the opportunity to discuss."),
            why=("Reflective essay tone, stock phrases recruiters flag, no project, number or "
                 "link to the posting."),
        ),
    },
    "answers": {
        "tr": BadExample(
            question="Neden bu pozisyona başvuruyorsunuz?",
            text=("Yenilikçi çözümler üreten öncü bir şirketin parçası olmak ve kariyer "
                  "yolculuğumda fark yaratmak benim için çok anlamlı."),
            why="Soruya cevap vermiyor, kişiye ya da işe dair tek bir olgu yok.",
        ),
        "en": BadExample(
            question="Why do you want this role?",
            text=("What I have found most meaningful is working on cutting-edge projects, and "
                  "this role aligns perfectly with my passion."),
            why="Vague, flattering and could be pasted into any form.",
        ),
    },
}


def _lang(lang: str | None) -> str:
    return "tr" if lang == "tr" else "en"


def good_examples(task: str, lang: str | None) -> list[Example]:
    return GOOD.get(task, {}).get(_lang(lang), [])


def bad_example(task: str, lang: str | None) -> BadExample | None:
    return BAD.get(task, {}).get(_lang(lang))


def all_examples(lang: str | None = None) -> list[str]:
    """Örtüşme denetimi için iyi ve kötü örneklerin metinleri (konu satırları dahil)."""
    langs = [_lang(lang)] if lang else ["tr", "en"]
    out: list[str] = []
    for task in FEWSHOT_TASKS:
        for lg in langs:
            for ex in GOOD[task][lg]:
                out += [t for t in (ex.subject, ex.text) if t]
            bad = BAD[task][lg]
            out += [t for t in (bad.subject, bad.text) if t]
    return out


def find_leak(text: str, lang: str | None = None, n: int = 6,
              exclude: list[str] | None = None) -> str | None:
    """Örneklere özgü uydurma adı ya da örneklerle n kelimelik örtüşmeyi döner."""
    from app.ats.engine import fold
    from app.ai.style.checker import find_overlap

    folded = fold(text or "")
    for name in LEAK_NAMES:
        if re.search(r"(?<![a-z0-9])" + re.escape(fold(name)) + r"(?![a-z0-9])", folded):
            return name
    skip = set(exclude or [])
    pool = [e for e in all_examples(lang) if e not in skip]
    return find_overlap(text or "", pool, n)


def _labels(lang: str) -> dict[str, str]:
    if lang == "tr":
        return {"good": "İYİ ÖRNEK", "bad": "KÖTÜ ÖRNEK", "why": "Neden kötü",
                "subject": "Konu", "question": "Soru", "head": "ÖRNEKLER"}
    return {"good": "GOOD EXAMPLE", "bad": "BAD EXAMPLE", "why": "Why it is bad",
            "subject": "Subject", "question": "Question", "head": "EXAMPLES"}


# Göreve özgü yapı kuralı; örnek bloğunun başına eklenir (her dilde aynı anlam).
TASK_RULES: dict[str, dict[str, str]] = {
    "outreach": {
        "tr": "İlk cümlede kim olduğunu ve hangi rolü istediğini söyle. Firmayla bağı yalnız verilen firma "
              "bilgisinde somut bir dayanak varsa kur, yoksa o cümleyi yazma.",
        "en": "The first sentence says who you are and which role you want. Link to the company only if the "
              "given company info offers something concrete, otherwise leave that sentence out.",
    },
    "cover_letter": {
        "tr": "İlk cümlede kim olduğunu ve hangi role başvurduğunu söyle. Eksik yönden söz edeceksen somut "
              "adını ver, yoksa hiç yazma.",
        "en": "The first sentence says who you are and which role you are applying for. Mention a gap only "
              "by naming it concretely, otherwise leave it out.",
    },
    "answers": {
        "tr": "Her cevabın ilk cümlesi soruyu doğrudan yanıtlar. Firmayla bağı yalnız ilan metninde somut bir "
              "dayanak varsa kur.",
        "en": "The first sentence of each answer answers the question directly. Link to the company only if "
              "the posting offers something concrete.",
    },
}


def task_rule(task: str, lang: str | None) -> str:
    return TASK_RULES.get(task, {}).get(_lang(lang), "")


def examples_block(task: str, lang: str | None) -> str:
    """Yalnız o görevin, yalnız o dildeki örnekleri. Görev desteklenmiyorsa boş metin."""
    if task not in FEWSHOT_TASKS:
        return ""
    lg = _lang(lang)
    lb = _labels(lg)
    parts = [f"{lb['head']}: {PREAMBLE}"]
    if task_rule(task, lg):
        parts.insert(0, task_rule(task, lg))
    for i, ex in enumerate(good_examples(task, lg), 1):
        head = f"[{lb['good']} {i}]"
        if ex.subject:
            head += f"\n{lb['subject']}: {ex.subject}"
        if ex.question:
            head += f"\n{lb['question']}: {ex.question}"
        parts.append(f"{head}\n{ex.text}")
    bad = bad_example(task, lg)
    if bad:
        head = f"[{lb['bad']}]"
        if bad.subject:
            head += f"\n{lb['subject']}: {bad.subject}"
        if bad.question:
            head += f"\n{lb['question']}: {bad.question}"
        parts.append(f"{head}\n{bad.text}\n{lb['why']}: {bad.why}")
    return "\n\n".join(parts)


def reviewer_rubric(lang: str | None, task: str = "outreach") -> str:
    """Bağımsız inceleme (görev `validate`) için sistem metni. Çıktı JSON:
    {ok: bool, issues: [str], subject?: str, body?: str}. task: outreach | cover_letter."""
    cover = task == "cover_letter"
    if _lang(lang) == "tr":
        what = "ön yazıyı" if cover else "başvuru e-postasını"
        have = "taslak, ilan metni" if cover else "taslak, firma bilgisi"
        length = ("Uzunluk: gövde 150-250 kelime; ilandaki 1-2 gereksinim Hayat Belgesindeki somut bir "
                  "olguyla eşleşmiş olmalı, eşleşme yoksa sorun." if cover else
                  "Kısa mı: gövde 60-120 kelime, konu satırı firma, rol ve en güçlü gerçek olguyu "
                  "taşıyor, istek küçük ve net.")
        src = "ilan metnine" if cover else "verilen firma bilgisine"
        out = ('{"ok": bool, "issues": [str], "body": str?}' if cover else
               '{"ok": bool, "issues": [str], "subject": str?, "body": str?}')
        fix = "düzeltilmiş body ver" if cover else "düzeltilmiş subject ve body ver"
        omit = "body verme" if cover else "subject ve body verme"
        return (
            f"Bir teknoloji firmasında işe alım yapan kişisin. Aşağıdaki {what} "
            f"30 saniyede okuyup karar verecek gibi incele. Elinde yalnız {have} ve "
            "gönderenin Hayat Belgesi var.\n"
            "Kontrol et:\n"
            "1. Kişiye dair her olgu Hayat Belgesinde açıkça yazıyor mu? Olmayan ya da abartılan "
            "olgu sorun.\n"
            f"2. Firma adı birebir doğru mu, firma hakkındaki cümle {src} somut olarak dayanıyor "
            "mu? Dayanaksız bağ, genel övgü, vizyon, misyon, kültür iltifatı sorun; o cümle çıkmalı.\n"
            "3. Yapay zeka ya da şablon kokan her cümle: kalıp açılış ve kapanış, tutku ve heyecan "
            "dili, düşünceli deneme tonu, tek tip olumlu ton, her firmaya gidebilecek cümle, adı "
            "verilmeyen içi boş eksik cümlesi.\n"
            "4. Parantez içi açıklama, uzun tire, büyük harf abartısı, ünlem yok.\n"
            "5. İlk cümle kim olduğunu ve hangi rolü istediğini söylüyor mu? Aynı olgu iki kez "
            "geçiyor mu?\n"
            f"6. {length} Uygun olgu yoksa o cümleyi abartma, çıkar.\n"
            "İmza ve iletişim satırlarını sistem ekler; bunları sorun sayma ve düzeltmeye yazma.\n"
            "Her sorun için sorunlu cümleyi tırnakla ve kısa gerekçesini yaz. Sorun varsa "
            f"{fix}; yeni olgu ekleme, dili koru. Sorun yoksa ok true, issues boş, {omit}.\n"
            f"Yalnız JSON döndür: {out}")
    what = "cover letter" if cover else "application email"
    have = "the draft, the job posting" if cover else "the draft, the company info"
    length = ("Length: body 150-250 words; 1-2 requirements from the posting are matched with a "
              "concrete fact from the Life Document, no match is an issue." if cover else
              "Short: body 60-120 words, subject carries company, role and the strongest real "
              "fact, the ask is small and clear.")
    src = "the job posting" if cover else "the given company info"
    out = ('{"ok": bool, "issues": [str], "body": str?}' if cover else
           '{"ok": bool, "issues": [str], "subject": str?, "body": str?}')
    fix = "a corrected body" if cover else "a corrected subject and body"
    omit = "omit body" if cover else "omit subject and body"
    return (
        f"You are a recruiter at a technology company. Review the {what} below as if "
        f"you had 30 seconds to decide. You only have {have} and the "
        "sender's Life Document.\n"
        "Check:\n"
        "1. Every fact about the sender is stated in the Life Document. Missing or inflated "
        "facts are issues.\n"
        f"2. The company name is exactly right and any sentence about the company rests on "
        f"something concrete in {src}. An unfounded link or generic praise of mission, vision "
        "or culture is an issue; that sentence goes.\n"
        "3. Every sentence that sounds AI-written or templated: stock openings and closings, "
        "passion and excitement language, reflective essay tone, uniform upbeat tone, lines "
        "that could go to any company, a vague gap sentence that names nothing.\n"
        "4. No parenthetical asides, no em dashes, no all-caps emphasis, no exclamation marks.\n"
        "5. The first sentence says who the sender is and which role they want. No fact is "
        "stated twice.\n"
        f"6. {length} If no fitting fact exists, drop the line rather than inflate it.\n"
        "The system adds the signature and contact lines; do not flag them or write them.\n"
        "For each issue quote the sentence and give a short reason. If there are issues, return "
        f"{fix} without adding facts, in the same language. If none, ok "
        f"is true, issues is empty, {omit}.\n"
        f"Return JSON only: {out}")


REVIEW_SCHEMA = {
    "type": "object", "required": ["ok", "issues"],
    "properties": {"ok": {"type": "boolean"}, "issues": {"type": "array", "items": {"type": "string"}},
                   "subject": {"type": "string"}, "body": {"type": "string"}},
}
