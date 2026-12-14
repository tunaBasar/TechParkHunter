"""Tek standart imza: modelin yazdığı kapanış/ad/iletişim satırlarını temizler, Başvuran
bilgilerinden imza ekler. Kampanya e-postası ve ön yazı aynı yardımcıyı kullanır.

İmza: [kapanış,] ad, e-posta; telefon yalnız kullanıcı girdiyse. Değerler her çağrıda
o kullanıcının Başvuran bilgilerinden gelir, burada hiçbir kişisel değer yoktur.
"""

from __future__ import annotations

import re

CLOSINGS = {"tr": "Saygılarımla,", "en": "Best regards,"}
CLOSING_RX = re.compile(r"^(saygılarımla|saygilarimla|sevgilerimle|iyi çalışmalar|teşekkürler|"
                        r"best regards|kind regards|warm regards|regards|sincerely|yours sincerely|"
                        r"best|thanks|thank you|cheers)[,.!]*$", re.I)
EMAIL_RX = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
PHONE_RX = re.compile(r"(?:\+?\d[\d\s().-]{8,}\d)")
URL_RX = re.compile(r"(?:https?://|www\.|github\.com|linkedin\.com)\S*", re.I)
_SEP_RX = re.compile(r"^\s*(?:--+|__+|—+)\s*$")
_LABEL_RX = re.compile(r"^\s*(?:e-?posta|e-?mail|mail|tel(?:efon)?|phone|gsm|cep|github|linkedin|"
                       r"portfolyo|portfolio|web)\s*[:：]", re.I)


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def _is_contact_line(line: str, name: str) -> bool:
    s = line.strip()
    if not s:
        return True
    if _SEP_RX.match(s) or _LABEL_RX.match(s) or CLOSING_RX.match(s):
        return True
    # e-posta/telefon/bağlantı içeren kısa satır ("Bana x@y adresinden ulaşabilirsiniz." dahil)
    if EMAIL_RX.search(s) or URL_RX.search(s):
        return len(s.split()) <= 12
    if PHONE_RX.search(s) and len(_digits(s)) >= 10 and len(s.split()) <= 8:
        return True
    if name and s.casefold().rstrip(".,") == name.strip().casefold():
        return True
    words = s.split()
    return (len(words) <= 4 and not re.search(r"[.!?:;]$", s)
            and all(w[:1].isupper() and re.fullmatch(r"[^\W\d_]+\.?", w) for w in words))


def strip_signature(text: str, name: str = "") -> tuple[str, str]:
    """Gövde sonundaki kapanış, ad, e-posta, telefon, bağlantı satırlarını atar.
    (gövde, modelin kapanış kalıbı ya da '') döner."""
    lines = (text or "").rstrip().splitlines()
    closing = ""
    while lines and _is_contact_line(lines[-1], name):
        last = lines.pop().strip()
        if CLOSING_RX.match(last):
            closing = last
        parts = re.split(r"(?<=[.!?])\s+", last)
        if len(parts) > 1 and (EMAIL_RX.search(last) or URL_RX.search(last)):
            # "Görüşme isterim. Bana x@y adresinden ulaşabilirsiniz.": yalnız iletişim cümlesi gider
            keep = [p for p in parts if not (EMAIL_RX.search(p) or URL_RX.search(p))]
            if keep:
                lines.append(" ".join(keep))
                break
    return "\n".join(lines).rstrip(), closing


def signature_lines(name: str, email: str = "", phone: str = "") -> list[str]:
    return [v.strip() for v in (name, email, phone) if (v or "").strip()]


def sign(body: str, *, name: str, email: str = "", phone: str = "", lang: str = "tr",
         closing: str | None = None) -> str:
    """Gövdeye tek imza ekler. closing=None: kapanış yok; '' : dile göre varsayılan."""
    body, model_closing = strip_signature(body, name)
    parts = []
    if closing is not None:
        c = closing or model_closing or CLOSINGS.get(lang, CLOSINGS["en"])
        parts.append(c if c.endswith(",") else c.rstrip(".!") + ",")
    parts += signature_lines(name, email, phone)
    return body.rstrip() + ("\n\n" + "\n".join(parts) if parts else "")


def applicant_contact(fallback_name: str = "") -> dict:
    """{name, email, phone} o kullanıcının Başvuran bilgilerinden."""
    try:
        from app.apply.applicant import full_name, get_applicant

        a = get_applicant()
        name = (a.get("cv_display_name") or "").strip() or full_name(a)
        return {"name": name or fallback_name, "email": (a.get("email") or "").strip(),
                "phone": (a.get("phone") or "").strip()}
    except Exception:  # noqa: BLE001 - bilgi okunamazsa yalnız ad
        return {"name": fallback_name, "email": "", "phone": ""}
