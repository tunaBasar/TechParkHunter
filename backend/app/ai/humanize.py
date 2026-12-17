"""Humanize: onay kuyruğundaki mail taslağını adayın kendi yazmış gibi duran sade bir dile çevirir.

- Kullanıcının mevcut sağlayıcısı ve yönlendirmesi ("outreach" görevi) kullanılır; yeni sağlayıcı yok.
- Prompt kullanıcıya özeldir (ayar `humanize_prompt`); boşsa DEFAULT_PROMPT. Varsayılan genel
  kurallar ve SAHTE bir örnek içerir; kişiye özel bilgi (ad, okul, başlangıç, şehir) BAŞVURAN ve
  FİRMA bölümlerinden, yani kullanıcının kendi verisinden gelir.
- Modele giden: taslak gövdesi (imzasız), konu, firma adı, açıklaması, web sitesi ve site metni,
  Hayat Belgesinden ilgili gerçekler (sistem metni), başvuran bilgileri (e-posta, telefon, adres hariç).
- İmza bloğu (ad, e-posta, telefon) modele HİÇ gitmez, özgün hâliyle geri eklenir. Konu, alıcı, ek
  değişmez; model yalnız yeni gövdeyi döndürür.
- Sonuç kodla temizlenir (madde işareti, başlık, kalın yazı, parantez, uzun tire) ve taslakların
  geçtiği aynı denetimden geçer. Önizleme hiçbir şey yazmaz; yazma `accept` ile olur, önceki gövde
  saklanır ve `revert` ile dönülür.
"""

from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

PROMPT_MAX = 8000
SITE_MAX = 2500

DEFAULT_PROMPT = """Sen bir iş başvurusu mailini, adayın kendi yazmış gibi duran sade bir Türkçeye çeviren bir editörsün. Adayın adı, okulu, mezuniyeti ve aradığı iş mesajdaki BAŞVURAN bölümünde, firmanın bilgileri FİRMA bölümünde.

Kurallar:
- Madde işareti, başlık, kalın yazı kullanma. Mail iki kısa paragraflık düz yazı olsun, toplam yaklaşık 70-100 kelime.
- Konuşur gibi, sade ve kibar yaz. Abartı ve klişe yok: "tutkulu", "dinamik", "katkı sağlama fırsatı", "ilgimi ifade etmek isterim", "başvurumu değerlendirdiğiniz için teşekkür ederim" gibi ifadeler kullanma.
- "Ben X" diye açma. CV'yi mailde tekrar etme, uzun teknoloji listesi yazma.
- Parantez içinde açıklama ya da çeviri yazma. Sektör terimleri İngilizce kalsın: backend, rate limiting, MFA, CI/CD pipeline.
- İlk paragraf: firmada gördüğü gerçek bir şey ve bunun adayın kendi işiyle bağı, mezuniyet bilgisi, bir ya da iki somut deneyim.
- İkinci paragraf: konum ve başlangıç, tek bir net istek ve "CV'm ekte."
- Konum, taşınma ve başlangıç bilgisini taslakta ya da BAŞVURAN bölümünde yazdığı gibi koru.
- Taslakta olmayan yeni bir bilgi, rakam, tarih, proje ya da firma iddiası ekleme. Taslaktaki gerçekleri silme, sadece daha doğal anlat.
- Her mail aynı kalıpla başlamasın. Cümle sırasını ve geçişleri mektuba göre değiştir.
- Selamlamayı ("Merhaba," veya "Merhaba Ali Bey,") koru. İmzayı yazma.
- Yalnızca yeni mail gövdesini döndür, açıklama ekleme.

Beğenilen örnek (başka bir adaya ait; olgularını kullanma, yalnız tonu ve yapıyı al):

Merhaba,

Haziran'da Örnekşehir Üniversitesi Bilgisayar Mühendisliği'nden mezun oluyorum, backend tarafında iş arıyorum. Sitenizde soğuk zincir takip yazılımınızı gördüm. Ben de bir süredir Kuzey Yazılım'da depo sensörlerinden veri toplayan bir servisin Python backend'ini yazıyorum. Daha önce Mavi Bulut'ta Spring Boot ile staj yaptım.

Ankara'dayım, Çankaya'daki ofisinize gelebilirim. Haziran'da başlayabilirim, isterseniz daha önce yarı zamanlı da başlarım. Uygun görürseniz kısa bir görüşme yapabilir miyiz? CV'm ekte."""

# Modele giden başvuran alanları: iletişim ve adres bilgisi gitmez (imza zaten ayrı).
APPLICANT_FIELDS = [("first_name", "Ad"), ("middle_name", "İkinci ad"), ("last_name", "Soyad"),
                    ("city", "Şehir"), ("district", "İlçe"), ("country", "Ülke"),
                    ("headline", "Unvan"), ("current_company", "Mevcut şirket"),
                    ("university", "Üniversite"), ("degree", "Bölüm"), ("graduation_year", "Mezuniyet yılı"),
                    ("work_permit_countries", "Çalışma izni olan ülkeler"),
                    ("relocation_countries", "Taşınmaya açık olduğu ülkeler")]


class HumanizeError(ValueError):
    """Kullanıcıya gösterilecek Türkçe neden."""


# --- ayarlar -------------------------------------------------------------------------------------

def settings_view() -> dict:
    from app.platform.settings import get_setting

    custom = (get_setting("humanize_prompt", "") or "").strip()
    return {"prompt": custom or DEFAULT_PROMPT, "default_prompt": DEFAULT_PROMPT,
            "custom": bool(custom), "auto": bool(get_setting("humanize_auto", False))}


def save_settings(prompt: str | None = None, auto: bool | None = None) -> dict:
    from app.outreach.store import now_iso
    from app.platform.settings import get_setting, set_setting

    if prompt is not None:
        text = prompt.replace("\r\n", "\n").strip()
        if len(text) > PROMPT_MAX:
            raise HumanizeError(f"Prompt en çok {PROMPT_MAX} karakter olabilir.")
        set_setting("humanize_prompt", "" if text == DEFAULT_PROMPT.strip() else text)
    if auto is not None:
        if auto and not get_setting("humanize_auto", False):
            # Yalnız bundan sonra oluşan taslaklar: o anki en büyük kuyruk kimliği eşik olur.
            from app.outreach import store

            last = max((i["id"] for i in store.list_items(statuses=None)), default=0)
            set_setting("humanize_auto_after_id", int(last))
            set_setting("humanize_auto_since", now_iso())
        set_setting("humanize_auto", bool(auto))
    return settings_view()


def active_prompt() -> str:
    from app.platform.settings import get_setting

    return (get_setting("humanize_prompt", "") or "").strip() or DEFAULT_PROMPT


# --- metin işlemleri ---------------------------------------------------------------------------

def split_signature(body: str, signer: str = "") -> tuple[str, str]:
    """(gövde, imza kuyruğu). Kuyruk modele gitmez, özgün hâliyle geri eklenir."""
    from app.ai.signature import strip_signature

    text = (body or "").replace("\r\n", "\n").rstrip()
    plain = strip_signature(text, signer)[0]
    tail = text[len(plain):] if text.startswith(plain) else ""
    return plain, tail


_FENCE = re.compile(r"^```[\w-]*\s*$|^```\s*$", re.M)
_BULLET = re.compile(r"^\s*(?:[-*•▪●◦‣]|\d{1,2}[.)])\s+")
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+", re.M)
_PAREN = re.compile(r"\s*\(([^()\n]*)\)")
_LEAD = re.compile(r"^\s*(?:konu|subject|gövde|body|mail|e-posta)\s*:\s*.*$", re.I)


def sanitize(text: str) -> tuple[str, list[str]]:
    """Modelin çıktısını düz yazıya indirger. (metin, yapılan düzeltmeler)."""
    fixes: list[str] = []
    t = (text or "").replace("\r\n", "\n").strip()
    if _FENCE.search(t):
        t = _FENCE.sub("", t).strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'“”":
        t = t[1:-1].strip()
    lines = t.split("\n")
    if lines and _LEAD.match(lines[0]) and not lines[0].lower().startswith(("merhaba", "sayın")):
        lines = lines[1:]
        fixes.append("Baştaki konu/başlık satırı çıkarıldı.")
    t = "\n".join(lines).strip()
    if _HEADING.search(t) or re.search(r"\*\*|__", t):
        t = _HEADING.sub("", t)
        t = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), t)
        t = t.replace("**", "").replace("__", "")
        fixes.append("Başlık ve kalın yazı kaldırıldı.")
    out: list[str] = []
    bullets = False
    for line in t.split("\n"):
        if _BULLET.match(line):
            bullets = True
            item = _BULLET.sub("", line).strip()
            if item and item[-1] not in ".!?":
                item += "."
            if out and out[-1].strip() and out[-1].strip()[-1] in ".!?" and not out[-1].endswith(":"):
                out[-1] = out[-1].rstrip() + " " + item
            elif out and out[-1].rstrip().endswith(":"):
                out[-1] = out[-1].rstrip()[:-1] + ". " + item
            else:
                out.append(item)
        else:
            out.append(line)
    if bullets:
        t = "\n".join(out)
        fixes.append("Madde işaretleri düz yazıya çevrildi.")
    if _PAREN.search(t):
        def _paren(m: re.Match) -> str:
            inner = m.group(1).strip()
            # Kısa açıklama/çeviri atılır; sayı ya da uzun içerik cümleye katılır (olgu kaybolmasın).
            if not inner or (len(inner) <= 40 and not re.search(r"\d", inner)):
                return ""
            return ", " + inner + ","
        t = _PAREN.sub(_paren, t)
        t = re.sub(r",\s*([.!?;:])", r"\1", t)
        t = re.sub(r",\s*,", ",", t)
        t = t.replace("(", "").replace(")", "")
        fixes.append("Parantezler kaldırıldı.")
    if re.search(r"\s[—–]\s|[—–]", t):
        t = re.sub(r"\s*[—–]\s*", ", ", t)
        fixes.append("Uzun tire virgüle çevrildi.")
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r" +([,.!?;:])", r"\1", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip(), fixes


# --- bağlam --------------------------------------------------------------------------------------

def applicant_block() -> str:
    try:
        from app.apply.applicant import get_applicant

        a = get_applicant()
    except Exception:  # noqa: BLE001
        return ""
    return "\n".join(f"{label}: {a[k]}" for k, label in APPLICANT_FIELDS if (a.get(k) or "").strip())


def _company_and_park(item: dict) -> tuple[dict | None, dict | None]:
    slug = item.get("campaign_park") or ""
    if not slug:
        return None, None
    from app.campaign import parks

    park = parks.get_park(slug) or {"slug": slug, "name": slug, "city": ""}
    c = next((x for x in parks.user_companies([slug])
              if str(x["id"]) == str(item.get("tk_company_id"))), None)
    return c, park


async def item_context(item: dict) -> tuple[str, str, str]:
    """(denetim bağlamı, firma bilgisi, modele giden FİRMA bölümü)."""
    c, park = _company_and_park(item)
    if c is not None:
        from app.campaign import sites

        try:
            company = sites.company_info(c, park)
        except Exception:  # noqa: BLE001  site okunamazsa kayıt bilgisiyle sürer
            log.exception("Firma bilgisi hazırlanamadı")
            company = f"Firma: {c.get('name') or ''}\nFaaliyet: {c.get('description') or ''}"
        context = f"Teknopark: {park.get('name') or ''}\nŞehir: {park.get('city') or ''}"
        block = f"Şehir: {park.get('city') or '-'}\nTeknopark: {park.get('name') or '-'}\n{company[:SITE_MAX + 1500]}"
        return context, company, block
    lines = [f"Firma: {item.get('company') or ''}"]
    if item.get("job_title"):
        lines.append(f"İlan: {item['job_title']}")
    if item.get("job_id"):
        try:
            from app.api.deps import get_job_store

            job = await get_job_store().get(item["job_id"])
            if job is not None:
                if job.location:
                    lines.append(f"Konum: {job.location}")
                lines.append(f"İlan metni: {(job.description or '')[:3000]}")
        except Exception:  # noqa: BLE001
            log.exception("İlan bağlamı okunamadı")
    text = "\n".join(lines)
    return text, "", text


def build_message(item: dict, plain: str, firm_block: str) -> str:
    me = applicant_block() or "-"
    return (f"KONU (değiştirme): {item.get('subject') or '-'}\n\n"
            f"FİRMA:\n{firm_block.strip() or '-'}\n\n"
            f"BAŞVURAN:\n{me}\n\n"
            f"TASLAK (imzasız gövde; yalnız bunun yeni hâlini döndür):\n{plain}")


def _signer() -> str:
    try:
        from app.campaign import template

        return template.load_profile().name
    except Exception:  # noqa: BLE001  başvuran bilgisi eksik: imza ayrılmadan çalışır
        try:
            from app.apply.applicant import full_name, get_applicant

            return full_name(get_applicant())
        except Exception:  # noqa: BLE001
            return ""


async def _run(task: str, system: str, prompt: str, **kw):
    """Testler bunu değiştirir."""
    from app.ai.router import run_task

    return await run_task(task, system, prompt, None, **kw)


# --- ana akış ------------------------------------------------------------------------------------

async def humanize_item(item: dict) -> dict:
    """Önizleme: {body, original, subject, fixes, dropped, warnings}. Hiçbir şey yazmaz.
    Hata: HumanizeError, sağlayıcı hataları (ProviderError ailesi)."""
    from app.ai.grounding import finalize_text_code
    from app.ai.signature import strip_signature
    from app.knowledge.store import corpus

    lang = item.get("lang") or "tr"
    signer = _signer()
    original = item.get("body") or ""
    plain, tail = split_signature(original, signer)
    if len(plain.strip()) < 20:
        raise HumanizeError("Humanize edilecek metin yok.")
    context, company, firm_block = await item_context(item)
    message = build_message(item, plain, firm_block)
    out = await _run("outreach", active_prompt(), message, lang=lang,
                     knowledge_query=f"{item.get('subject') or ''}\n{plain}", max_tokens=1500, examples=False)
    if isinstance(out, dict):
        out = out.get("body") or out.get("text") or ""
    text, fixes = sanitize(str(out or ""))
    stripped = strip_signature(text, signer)[0].strip()
    if stripped != text:
        fixes.append("Modelin eklediği imza satırları çıkarıldı.")
        text = stripped
    if not text:
        raise HumanizeError("Yapay zeka boş metin döndürdü; tekrar dene.")
    ratio = len(text) / max(1, len(plain.strip()))
    if ratio < 0.35 or ratio > 2.0:
        raise HumanizeError("Yeni metnin uzunluğu özgününden çok farklı; taslak değiştirilmedi. Tekrar dene.")
    res = finalize_text_code(text, lang, context, corpus_text=corpus(), company=company)
    dropped = [{"metin": r["text"][:200], "neden": r["reasons"][:3]} for r in res["grounding"]["removed"]]
    dropped += [{"metin": t[:200], "neden": [why]}
                for why, key in (("üslup", "dropped"), ("yineleme", "duplicates")) for t in res["style"][key]]
    warnings = [f"{u['text'][:80]} ({u['reasons'][0]})" for u in res.get("unverified") or [] if u.get("reasons")]
    final = (res["text"] or "").strip()
    if not final:
        raise HumanizeError("Denetimden sonra metin kalmadı; taslak değiştirilmedi.")
    return {"body": final + tail, "original": original, "subject": item.get("subject") or "",
            "fixes": fixes, "dropped": dropped, "warnings": warnings}


def accept(item_id: int, body: str, original: str) -> dict:
    """Önizlemeyi taslağa yazar; önceki gövde `prev_body`'de kalır. Konu, alıcı, ek değişmez."""
    from app.outreach import store

    item = store.get(item_id)
    if not item:
        raise LookupError("Taslak bulunamadı.")
    if item["type"] != "email" or item["status"] not in ("draft", "failed"):
        raise HumanizeError("Yalnızca e-posta taslakları düzenlenebilir.")
    body = (body or "").replace("\r\n", "\n").strip()
    if not body or len(body) > PROMPT_MAX:
        raise HumanizeError("Metin 1-8000 karakter olmalı.")
    if (item.get("body") or "") != (original or ""):
        raise HumanizeError("Taslak bu sırada değişti; yeniden humanize et.")
    store.update(item_id, {"body": body, "prev_body": item.get("body") or "", "humanized_at": store.now_iso()})
    _recheck(item_id)
    return store.get(item_id)


def revert(item_id: int) -> dict:
    from app.outreach import store

    item = store.get(item_id)
    if not item:
        raise LookupError("Taslak bulunamadı.")
    if item["status"] not in ("draft", "failed"):
        raise HumanizeError("Yalnızca taslaklar düzenlenebilir.")
    if not item.get("prev_body"):
        raise HumanizeError("Geri alınacak önceki sürüm yok.")
    store.update(item_id, {"body": item["prev_body"], "prev_body": "", "humanized_at": ""})
    _recheck(item_id)
    return store.get(item_id)


def _recheck(item_id: int) -> None:
    try:
        from app.campaign import prepare

        prepare.recheck_draft(item_id)
    except Exception:  # noqa: BLE001  kayıt uyarı hesabına bağlı değil
        log.exception("Taslak yeniden incelenemedi")


# --- otomatik humanize ---------------------------------------------------------------------------

AUTO_BATCH = 3


async def auto_job() -> dict:
    """Ayar açıksa, açıldıktan sonra oluşan e-posta taslaklarını humanize edip kaydeder (önceki
    gövde saklanır, Geri al ile dönülür). Uygulama açıkken birkaç dakikada bir çalışır."""
    from app.ai.providers.base import ProviderError, ProviderLimited, ProviderNotConfigured
    from app.outreach import store
    from app.platform.settings import get_setting

    if not get_setting("humanize_auto", False):
        return {"done": 0}
    after = int(get_setting("humanize_auto_after_id", 0) or 0)
    todo = [i for i in store.list_items(type="email", statuses=("draft",))
            if i["id"] > after and not i.get("humanized_at") and not i.get("humanize_state")]
    done = 0
    for item in todo[:AUTO_BATCH]:
        try:
            res = await humanize_item(item)
            accept(item["id"], res["body"], item.get("body") or "")
            store.update(item["id"], {"humanize_state": "auto"})
            done += 1
        except (ProviderLimited, ProviderNotConfigured):
            break  # sağlayıcı yok ya da sınırda: sonra yeniden denenir
        except (HumanizeError, ProviderError) as exc:
            cur = store.get(item["id"]) or {}
            warnings = [w for w in cur.get("warnings") or [] if not str(w).startswith("Otomatik humanize")]
            warnings.append(f"Otomatik humanize yapılamadı: {str(exc)[:160]}")
            store.update(item["id"], {"humanize_state": "auto_failed", "warnings": warnings})
    return {"done": done}
