"""Güvenli tıklama ve yazma: form doldurucunun sayfaya dokunduğu TEK yer.

`app/apply` ve `app/live` içinde `.click(`, `.press("Enter")`, `form.submit`
yalnızca bu dosyada geçebilir (tests/test_apply_safety.py bunu denetler).

Kurallar (prompt'la gevşetilemez):
- Son gönderim butonları (submit/apply/send/complete, başvur/gönder/tamamla...)
  asla tıklanmaz. İleri adım butonları (Next/Continue/Review, İleri/Devam/İncele)
  izinlidir. Bilinmeyen buton tıklanmaz.
- Şifre ve TC kimlik alanları asla doldurulmaz.
- Pazarlama/bülten onay kutuları işaretlenmez.
"""

from __future__ import annotations

import logging
import re

from app.ats.engine import fold

log = logging.getLogger(__name__)


class UnsafeAction(RuntimeError):
    """Güvenlik kuralı ihlal edilecekti; işlem yapılmadı."""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", fold(text or "")).strip()


def _has(text: str, words) -> bool:
    t = _norm(text)
    return any(re.search(r"(?<![a-z0-9])" + re.escape(_norm(w)) + r"(?![a-z0-9])", t) for w in words)


# Son gönderim: fold edilmiş (ı->i, ş->s ...) karşılaştırılır.
SUBMIT_WORDS = [
    "submit", "submit application", "apply", "apply now", "send", "send application",
    "complete", "complete application", "finish", "confirm",
    "başvur", "başvuru yap", "başvuruyu gönder", "başvuruyu tamamla", "basvurunu gonder",
    "gönder", "tamamla", "bitir", "onayla", "kaydet ve gönder", "yolla", "submit my application",
]
NEXT_WORDS = [
    "next", "continue", "review", "next step", "continue to next step", "review your application",
    "ileri", "devam", "devam et", "sonraki", "sonraki adım", "incele", "gözden geçir", "önizle",
]
# Başvuru formunu AÇAN butonlar (henüz form alanı yokken, yalnızca sayfada form yokken).
OPEN_WORDS = ["easy apply", "kolay başvuru", "apply for this job", "apply for this position",
              "i'm interested", "ilana başvur", "hemen başvur", "başvuru formu"]

SENSITIVE_WORDS = ["password", "passwd", "şifre", "parola", "tc", "tckn", "tc kimlik", "kimlik",
                   "kimlik no", "identity number", "national id", "national identity",
                   "social security", "ssn", "citizen id", "tcno", "tc_no", "tc-no", "tcKimlik"]
MARKETING_WORDS = ["newsletter", "bülten", "marketing", "pazarlama", "promotional", "promosyon",
                   "kampanya", "ticari elektronik ileti", "iys", "e-bülten", "talent community",
                   "job alerts", "iş alarmı", "updates about", "haber bülteni", "sms", "offers"]

# Gönüllü kimlik (EEO) soruları: yapay zekaya sorulmaz, tahmin edilmez; yalnız kayıtlı cevap, yoksa boş.
EEO_WORDS = [
    "gender", "gender identity", "cinsiyet", "cinsiyetiniz", "race", "racial",
    "ethnicity", "ethnic", "ethnic origin", "irk", "ırk", "etnik",
    "etnik köken", "hispanic", "latino", "latinx", "veteran", "veteran status",
    "protected veteran", "gazilik", "disability", "disabled", "engelli",
    "engellilik", "sexual orientation", "cinsel yönelim", "lgbt", "lgbtq", "lgbtqia",
    "transgender", "trans", "pronoun", "pronouns", "zamir", "zamirler",
    "voluntary self identification", "voluntary self-identification", "self identify", "self-identify", "self identification", "eeo",
    "equal employment opportunity", "demographic", "demografik",
]


def is_eeo(text: str) -> bool:
    return _has((text or "").replace("_", " ").replace("-", " "), EEO_WORDS) or _has(text, EEO_WORDS)


def classify_button(text: str) -> str:
    """'submit' | 'next' | 'other'. Gönderim kelimesi her şeyden önce gelir."""
    t = _norm(text)
    if not t:
        return "other"
    if _has(t, SUBMIT_WORDS):
        return "submit"
    if _has(t, NEXT_WORDS):
        return "next"
    return "other"


def is_open_button(text: str) -> bool:
    return _has(text, OPEN_WORDS)


def _compact(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", fold(s or ""))


def is_sensitive(meta: dict) -> bool:
    """meta: type, name, id, label, placeholder, autocomplete, aria."""
    if (meta.get("type") or "").lower() == "password":
        return True
    if "password" in (meta.get("autocomplete") or "").lower():
        return True
    blob = " ".join(str(meta.get(k) or "") for k in ("name", "id", "label", "placeholder", "aria"))
    if _has(blob.replace("_", " ").replace("-", " "), SENSITIVE_WORDS):
        return True
    compact = {_compact(str(meta.get(k) or "")) for k in ("name", "id")}
    return any(c in {"tc", "tckn", "tcno", "tckimlik", "tckimlikno", "nationalid", "identitynumber"}
               or c.startswith(("tckimlik", "password", "sifre", "parola")) for c in compact if c)


def is_marketing(text: str) -> bool:
    return _has(text, MARKETING_WORDS)


_META_JS = """el => {
  const lab = [];
  if (el.labels) for (const l of el.labels) lab.push(l.innerText);
  const by = el.getAttribute('aria-labelledby');
  if (by) for (const id of by.split(/\\s+/)) { const n = document.getElementById(id); if (n) lab.push(n.innerText); }
  const isBtn = el.tagName === 'BUTTON' || (el.tagName === 'INPUT' && ['submit','button','image','reset'].includes((el.type||'').toLowerCase())) || el.getAttribute('role') === 'button' || el.tagName === 'A';
  const form = el.form || el.closest('form');
  const t = (el.type || el.getAttribute('type') || '').toLowerCase();
  const submitter = !!form && ((el.tagName === 'BUTTON' && (t === '' || t === 'submit')) || (el.tagName === 'INPUT' && (t === 'submit' || t === 'image')));
  // Tanınmış çok adımlı kapsayıcı: dialog/form içinde ilerleme çubuğu ya da "Adım 2/4", "Step 2 of 4".
  const dlg = el.closest('[role=dialog], dialog');
  const box = dlg || (form ? (form.parentElement || form) : null);
  const stepRx = /(?:ad[ıi]m|step)\s*(\d+)\s*(?:\/|of|-)\s*(\d+)/i;
  let stepped = false, step_current = null, step_total = null;
  if (box) {
    const sm = stepRx.exec(box.innerText || '');
    const pb = box.querySelector('[role=progressbar]');
    const pr = box.querySelector('progress');
    if (sm) { stepped = true; step_current = +sm[1]; step_total = +sm[2]; }
    else if (pb && pb.getAttribute('aria-valuenow') !== null && pb.getAttribute('aria-valuemax') !== null) {
      stepped = true; step_current = +pb.getAttribute('aria-valuenow'); step_total = +pb.getAttribute('aria-valuemax'); }
    else if (pr && pr.hasAttribute('value')) { stepped = true; step_current = +pr.value; step_total = +pr.max; }
    else if (pb || pr) { stepped = true; }
  }
  return {tag: el.tagName.toLowerCase(), type: t, stepped, step_current, step_total, name: el.name || el.getAttribute('name') || '',
    id: el.id || '', label: lab.join(' '), placeholder: el.getAttribute('placeholder') || '',
    autocomplete: el.getAttribute('autocomplete') || '', aria: el.getAttribute('aria-label') || '',
    text: isBtn ? ((el.innerText || el.value || '') + ' ' + (el.getAttribute('aria-label') || '')).trim() : '',
    submitter, checked: !!el.checked, href: el.getAttribute('href') || ''};
}"""


async def element_meta(locator) -> dict:
    return await locator.evaluate(_META_JS)


def check_click(meta: dict, purpose: str, *, form_present: bool = False) -> str | None:
    """Tıklama yasaksa nedenini döner (saf fonksiyon, testlenir)."""
    text = meta.get("text") or meta.get("aria") or ""
    kind = classify_button(text)
    if purpose == "next":
        if kind != "next":
            return f"İleri butonu değil ({kind}): {text[:40]}"
        if meta.get("submitter"):
            # Tek sayfalık formda ya da son adımda form gönderici "Devam/Next" son gönderim olabilir.
            if not meta.get("stepped"):
                return f"Form gönderici ileri butonu ({text[:40]}) adım göstergesi olmayan formda tıklanmaz; kontrol sende."
            cur, tot = meta.get("step_current"), meta.get("step_total")
            if cur is not None and tot is not None and cur >= tot:
                return f"Son adımdaki form gönderici ileri butonu ({text[:40]}) tıklanmaz; kontrol sende."
        return None
    if purpose == "open":
        if form_present:
            return "Form zaten açık; açma butonu tıklanmaz."
        if not is_open_button(text):
            return f"Bilinmeyen açma butonu: {text[:40]}"
        if meta.get("submitter"):
            return "Form gönderici buton açma amacıyla tıklanmaz."
        return None
    if purpose == "check":
        if meta.get("type") not in ("checkbox", "radio"):
            return "Onay kutusu değil."
        blob = " ".join(str(meta.get(k) or "") for k in ("label", "aria", "name", "id"))
        if meta.get("type") == "checkbox" and is_marketing(blob):
            return "Pazarlama/bülten onayı işaretlenmez."
        if meta.get("submitter"):
            return "Gönderici."
        return None
    return f"Bilinmeyen amaç: {purpose}"


async def safe_click(locator, purpose: str, *, form_present: bool = False, timeout: float = 5000) -> dict:
    """Otomasyonun yaptığı her tıklama buradan geçer. Yasaksa UnsafeAction."""
    meta = await element_meta(locator)
    reason = check_click(meta, purpose, form_present=form_present)
    if reason:
        log.info("safe_click reddetti: %s", reason)
        raise UnsafeAction(reason)
    await locator.click(timeout=timeout)
    return meta


async def safe_fill(locator, value: str, *, kind: str = "text") -> bool:
    """Otomasyonun yaptığı her yazma buradan geçer. Hassas alan -> UnsafeAction.

    kind: text | select | file. Enter'a asla basılmaz (örtük gönderim olmasın).
    """
    meta = await element_meta(locator)
    if is_sensitive(meta):
        raise UnsafeAction("Şifre/kimlik alanı doldurulmaz.")
    if kind == "file":
        if meta.get("type") != "file":
            raise UnsafeAction("Dosya alanı değil.")
        await locator.set_input_files(value)
        return True
    if kind == "select" or meta.get("tag") == "select":
        try:
            await locator.select_option(label=value, timeout=2000)
            return True
        except Exception:
            opts = await locator.evaluate("el => Array.from(el.options).map(o => o.label || o.text)")
            want = _norm(value)
            for o in opts:
                if want and (want in _norm(o) or _norm(o) in want) and _norm(o):
                    await locator.select_option(label=o, timeout=2000)
                    return True
            return False
    if meta.get("type") in ("checkbox", "radio", "submit", "button", "image", "reset", "hidden"):
        raise UnsafeAction("Yazılabilir alan değil.")
    await locator.fill(value, timeout=3000)
    return True
