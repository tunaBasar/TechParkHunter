"""E-posta taslağını doğallaştırma (humanize).

Kullanıcının kendi yapay zeka sağlayıcısıyla tek çağrı ("outreach" görevinin sağlayıcısı ve
yazım kuralları, örnekleri, Hayat Belgesi bağlamı), ardından taslakların geçtiği aynı kod
denetimi: Hayat Belgesinde ya da alıcı bağlamında olmayan ad, sayı, teknoloji içeren cümle ve
üslup kuralına takılan cümle çıkarılır, çıkarılanlar raporlanır. Dış "humanizer" servisi
kullanılmaz: mail metni üçüncü bir tarafa gitmez ve aynı olgu denetiminden geçer.

İmza ve iletişim satırları sağlayıcıya gönderilmez, özgün hâliyle geri eklenir.
Hiçbir şey gönderilmez; sonuç önizlemedir, kaydı kullanıcı (ya da onun isteğiyle Claude) yapar.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

SCHEMA = {"type": "object", "required": ["body", "changes"],
          "properties": {"body": {"type": "string"},
                         "changes": {"type": "array", "items": {"type": "string"}}}}

SYSTEM = {
    "tr": (
        "Sana kullanıcının yazdığı bir e-posta taslağı verilecek. Görevin metni insan yazmış gibi "
        "doğallaştırmak; içeriği değil, anlatımı değiştirirsin.\n"
        "- Olguları aynen koru: proje, teknoloji, sayı, tarih, kurum, kişi, şehir. Yeni olgu ekleme, "
        "olgu çıkarma, abartma.\n"
        "- Anlamı ve paragraf sırasını koru. Uzunluk özgün metne yakın kalsın.\n"
        "- Yapay zeka kokan kalıpları at: abartılı sıfatlar, \"tutkuluyum\", \"heyecan duyuyorum\", "
        "\"değerli ekibiniz\", üçlü sıralamalar, hep aynı uzunlukta cümleler, \"Ayrıca\" ve \"Bunun yanı "
        "sıra\" ile başlayan cümle zincirleri, gereksiz resmi dil.\n"
        "- Cümle uzunluklarını çeşitlendir. Sade, saygılı ve günlük bir Türkçe kullan, \"siz\" hitabını "
        "koru.\n"
        "- Hitap satırını (ör. \"Merhaba Yusuf Bey,\") olduğu gibi bırak. İmza, e-posta, telefon satırı "
        "yazma.\n"
        "- Yazım hatası, emoji, ünlem ve uzun tire ekleme.\n"
        "changes: yaptığın değişiklikleri en çok 5 kısa Türkçe madde olarak yaz. Metin zaten doğalsa "
        "body'yi aynen döndür ve changes'a \"Değişiklik gerekmedi.\" yaz."
    ),
    "en": (
        "You will get an email draft written by the user. Make it read as if a person wrote it; "
        "change the wording, not the content.\n"
        "- Keep every fact exactly: projects, technologies, numbers, dates, organizations, people, "
        "places. Add none, drop none, exaggerate none.\n"
        "- Keep the meaning and paragraph order. Stay close to the original length.\n"
        "- Remove AI-sounding patterns: inflated adjectives, \"passionate\", \"thrilled\", \"esteemed "
        "team\", lists of three, uniform sentence length, chains of \"Additionally\" and "
        "\"Furthermore\", stiff formality.\n"
        "- Vary sentence length. Plain, polite, everyday English.\n"
        "- Keep the greeting line as it is. Do not write signature, email or phone lines.\n"
        "- No typos, emoji, exclamation marks or em dashes.\n"
        "changes: up to 5 short notes on what you changed. If the text already reads naturally, "
        "return body unchanged and changes [\"No change needed.\"]."
    ),
}

MIN_RATIO, MAX_RATIO = 0.5, 1.6


class HumanizeError(ValueError):
    """Kullanıcıya gösterilecek Türkçe neden."""


async def _run(task: str, system: str, prompt: str, schema: dict, **kw):
    """Testler bunu değiştirir."""
    from app.ai.router import run_task

    return await run_task(task, system, prompt, schema, **kw)


def split_signature(body: str, signer: str = "") -> tuple[str, str]:
    """(gövde, imza kuyruğu). Kuyruk özgün hâliyle geri eklenir."""
    from app.ai.signature import strip_signature

    text = (body or "").replace("\r\n", "\n").rstrip()
    plain = strip_signature(text, signer)[0]
    tail = text[len(plain):] if text.startswith(plain) else ""
    return plain, tail


async def humanize_text(body: str, *, lang: str = "tr", context: str = "", signer: str = "") -> dict:
    """{body, changes, dropped}. Hata: HumanizeError, sağlayıcı hataları (ProviderError ailesi)."""
    from app.ai.grounding import finalize_text_code
    from app.ai.signature import strip_signature
    from app.knowledge.store import corpus

    lang = lang if lang in SYSTEM else "tr"
    plain, tail = split_signature(body, signer)
    if len(plain.strip()) < 20:
        raise HumanizeError("Doğallaştırılacak metin yok.")
    prompt = (f"TASLAK:\n{plain}\n\n"
              f"ALICI BAĞLAMI (bilgi için; olgu olarak metne ekleme):\n{context.strip() or '-'}")
    out = await _run("outreach", SYSTEM[lang], prompt, SCHEMA, lang=lang, knowledge_query=plain,
                     max_tokens=2000)
    if not isinstance(out, dict):
        raise HumanizeError("Yapay zeka beklenen biçimde yanıt vermedi; tekrar dene.")
    new = strip_signature(str(out.get("body") or "").replace("\r\n", "\n").strip(), signer)[0].strip()
    if not new:
        raise HumanizeError("Yapay zeka boş metin döndürdü; tekrar dene.")
    ratio = len(new) / max(1, len(plain.strip()))
    if not MIN_RATIO <= ratio <= MAX_RATIO:
        raise HumanizeError("Yeni metnin uzunluğu özgününden çok farklı; değiştirilmedi. Tekrar dene.")
    res = finalize_text_code(new, lang, context, corpus_text=corpus())
    dropped = [{"metin": r["text"][:200], "neden": r["reasons"][:3]} for r in res["grounding"]["removed"]]
    dropped += [{"metin": t[:200], "neden": [why]}
                for why, key in (("üslup", "dropped"), ("yineleme", "duplicates")) for t in res["style"][key]]
    text = (res["text"] or "").strip()
    if not text:
        raise HumanizeError("Denetimden sonra metin kalmadı; taslak değiştirilmedi.")
    changes = [str(c).strip()[:200] for c in (out.get("changes") or []) if str(c).strip()][:5]
    return {"body": text + tail, "changes": changes, "dropped": dropped}


async def item_context(item: dict) -> str:
    """Taslağın alıcı bağlamı: kampanya firması ve teknoparkı ya da ilan."""
    slug = item.get("campaign_park") or ""
    if slug:
        from app.campaign import parks, prepare

        park = parks.get_park(slug) or {"name": slug, "city": ""}
        c = next((x for x in parks.user_companies([slug])
                  if str(x["id"]) == str(item.get("tk_company_id"))), None) or {"name": item.get("company") or ""}
        return prepare.campaign_context(c, park)
    lines = [f"Firma: {item.get('company') or ''}"]
    if item.get("job_title"):
        lines.append(f"İlan: {item['job_title']}")
    if item.get("job_id"):
        try:
            from app.api.deps import get_job_store

            job = await get_job_store().get(item["job_id"])
            if job is not None:
                lines.append((job.description or "")[:3000])
        except Exception:  # noqa: BLE001  ilan okunamazsa bağlam kısa kalır
            log.exception("İlan bağlamı okunamadı")
    return "\n".join(lines)


def _signer() -> str:
    try:
        from app.campaign import template

        return template.load_profile().name
    except Exception:  # noqa: BLE001  başvuran bilgisi eksik: imza ayrılmadan çalışır
        return ""


async def humanize_item(item: dict) -> dict:
    return await humanize_text(item.get("body") or "", lang=item.get("lang") or "tr",
                               context=await item_context(item), signer=_signer())
