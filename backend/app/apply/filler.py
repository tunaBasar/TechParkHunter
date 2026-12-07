"""Genel ve siteye özel form doldurucu. Son adımda durur, asla göndermez.

Akış (en fazla MAX_STEPS adım):
1. Kapsamı bul (LinkedIn Easy Apply modalı / görünür dialog / en büyük form / sayfa).
2. Boş görünür alanları etiketlerine göre başvuran bilgileri, form cevapları ve
   cover letter ile doldur (`safe_fill`). Şifre/TC alanlarına dokunma.
3. CV (ve varsa cover letter) dosya alanlarına yükle.
4. Butonları sınıfla: gönderim butonu görünüyorsa DUR (son adım). Yalnızca ileri
   butonu varsa `safe_click(..., "next")`. Bilinmeyen durumda DUR, kullanıcıya bırak.
"""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from urllib.parse import urlparse

from app.apply.applicant import full_name
from app.apply.safety import (UnsafeAction, _norm, classify_button, is_open_button, is_sensitive,
                              safe_click, safe_fill)

log = logging.getLogger(__name__)
MAX_STEPS = 12

# (anahtar, fold edilmiş etiket kalıbı). Sıra önemli: ilk eşleşen kazanır.
FIELD_RULES: list[tuple[str, str]] = [
    ("cover_letter", r"cover letter|on yazi|onyazi|motivation letter|motivasyon mektubu|ust yazi"),
    ("why_company", r"why .*(us|company|join|work|interested)|neden .*(sirket|biz|calismak|basvur)|motivation|motivasyon"),
    ("salary", r"salary|maas|ucret|compensation|pay expectation"),
    ("notice_period", r"notice period|ihbar"),
    ("start_date", r"start date|when can you start|earliest start|baslangic|ne zaman basla|ise baslama|availability"),
    ("work_authorization", r"authori[sz]|work permit|calisma izni|visa|sponsor"),
    ("relocation", r"relocat|tasinma|tasinabilir"),
    ("remote", r"remote|uzaktan|hybrid|hibrit|on.?site|ofisten"),
    ("years_experience", r"years of experience|how many years|deneyim yili|kac yil"),
    ("how_heard", r"how did you hear|where did you (hear|find)|nereden (duy|ogren)"),
    ("about", r"about yourself|tell us about|kendinizden|kendinizi tanit"),
    ("linkedin", r"linkedin"),
    ("github", r"github"),
    ("portfolio", r"portfolio|portfolyo|website|web site|personal site|kisisel site|url"),
    ("email", r"e-?mail|e-?posta|eposta"),
    ("phone", r"phone|telefon|mobile|gsm|cep"),
    ("middle_name", r"middle name|ikinci ad"),
    ("full_name", r"full name|ad soyad|adiniz soyadiniz|adi soyadi|^name$|^your name|^isim soyisim"),
    ("first_name", r"first name|given name|forename|^ad$|^adiniz|^isim$|^isminiz|first_?name|firstname"),
    ("last_name", r"last name|surname|family name|soyad|last_?name|lastname"),
    ("postal_code", r"postal|zip|posta kodu"),
    ("city", r"\bcity\b|sehir|^il$|town"),
    ("district", r"district|ilce"),
    ("country", r"country|ulke"),
    ("location", r"location|konum|where are you based|yasadiginiz yer"),
    ("address", r"address|adres"),
    ("current_company", r"current company|current employer|mevcut sirket|calistiginiz sirket"),
    ("headline", r"current title|job title|headline|unvan"),
    ("university", r"university|school|universite|okul"),
    ("degree", r"degree|discipline|bolum|derece"),
    ("graduation_year", r"graduation|mezuniyet"),
    ("pronouns", r"pronoun|hitap"),
]
_RULES = [(k, re.compile(p)) for k, p in FIELD_RULES]

SCOPE_JS = """() => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const cands = [
    ...document.querySelectorAll('.jobs-easy-apply-modal, [data-test-modal][role=dialog], [role=dialog], dialog[open]')
  ].filter(vis).filter(d => d.querySelector('input,textarea,select,button'));
  document.querySelectorAll('[data-tph-dialog]').forEach(e => e.removeAttribute('data-tph-dialog'));
  if (!cands.length) return null;
  cands[cands.length - 1].setAttribute('data-tph-dialog', '1');
  return '[data-tph-dialog]';
}"""

COLLECT_JS = """(scopeSel) => {
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  let scope = document.body;
  if (scopeSel) { const all = [...document.querySelectorAll(scopeSel)].filter(vis); if (all.length) scope = all[all.length-1]; }
  else {
    const forms = [...document.querySelectorAll('form')].filter(vis);
    let best = null, n = 0;
    for (const f of forms) { const c = f.querySelectorAll('input,textarea,select').length; if (c > n) { n = c; best = f; } }
    if (best && n >= 2) scope = best;
  }
  document.querySelectorAll('[data-tph-idx]').forEach(e => e.removeAttribute('data-tph-idx'));
  document.querySelectorAll('[data-tph-scope]').forEach(e => e.removeAttribute('data-tph-scope'));
  scope.setAttribute('data-tph-scope', '1');
  const ctxText = el => {
    let n = el.parentElement, out = '';
    for (let i = 0; i < 4 && n && n !== scope; i++, n = n.parentElement) {
      const t = (n.innerText || '').trim();
      if (t && t.length < 300) { out = t; }
      if (n.tagName === 'FIELDSET' || n.tagName === 'LABEL') break;
    }
    return out;
  };
  const fields = [], buttons = [];
  let i = 0;
  for (const el of scope.querySelectorAll('input,textarea,select')) {
    const t = (el.type || '').toLowerCase();
    if (['hidden','submit','button','image','reset'].includes(t)) continue;
    if (t === 'file' ? !(vis(el) || (el.parentElement && vis(el.parentElement))) : (!vis(el) || el.disabled || el.readOnly)) continue;
    const idx = 'f' + (i++);
    el.setAttribute('data-tph-idx', idx);
    const lab = [];
    if (el.labels) for (const l of el.labels) lab.push(l.innerText);
    const by = el.getAttribute('aria-labelledby');
    if (by) for (const id of by.split(/\\s+/)) { const n = document.getElementById(id); if (n) lab.push(n.innerText); }
    fields.push({idx, tag: el.tagName.toLowerCase(), type: t, name: el.name || '', id: el.id || '',
      label: lab.join(' ').trim(), placeholder: el.getAttribute('placeholder') || '',
      aria: el.getAttribute('aria-label') || '', autocomplete: el.getAttribute('autocomplete') || '',
      context: ctxText(el), value: (t === 'checkbox' || t === 'radio') ? (el.checked ? 'on' : '') : (el.value || ''),
      required: el.required || el.getAttribute('aria-required') === 'true',
      accept: el.getAttribute('accept') || ''});
  }
  let j = 0;
  for (const el of scope.querySelectorAll('button, input[type=submit], input[type=button], [role=button]')) {
    if (!vis(el) || el.disabled) continue;
    const idx = 'b' + (j++);
    el.setAttribute('data-tph-idx', idx);
    buttons.push({idx, text: ((el.innerText || el.value || '') + ' ' + (el.getAttribute('aria-label') || '')).trim()});
  }
  return {fields, buttons, scoped: scope !== document.body, url: location.href};
}"""


def prepare_url(url: str) -> str:
    """Bilinen ATS'lerde doğrudan başvuru formunun adresine gider."""
    u = urlparse(url or "")
    host, path = u.netloc.lower(), u.path.rstrip("/")
    if host.endswith("jobs.lever.co") and path.count("/") >= 2 and not path.endswith("/apply"):
        return f"{u.scheme}://{u.netloc}{path}/apply"
    if host.endswith("apply.workable.com") and "/j/" in path and not path.endswith("/apply"):
        return f"{u.scheme}://{u.netloc}{path}/apply/"
    return url


def site_of(url: str) -> str:
    h = urlparse(url or "").netloc.lower()
    for key, marker in (("linkedin", "linkedin.com"), ("greenhouse", "greenhouse.io"),
                        ("lever", "lever.co"), ("workable", "workable.com"),
                        ("kariyernet", "kariyer.net"), ("youthall", "youthall.com")):
        if marker in h:
            return key
    return "generic"


def match_key(meta: dict) -> str | None:
    primary = " ".join(str(meta.get(k) or "") for k in ("label", "aria", "placeholder"))
    for blob in (primary, meta.get("name", "") + " " + meta.get("id", ""), meta.get("context", "")):
        b = _norm(blob.replace("_", " ").replace("-", " ") if blob is not primary else blob)
        b = re.sub(r"\s+", " ", re.sub(r"[*:()?!.,]", " ", b)).strip()
        if not b.strip():
            continue
        for key, rx in _RULES:
            if rx.search(b):
                return key
    t = (meta.get("type") or "").lower()
    ac = (meta.get("autocomplete") or "").lower()
    if t == "email" or ac == "email":
        return "email"
    if t == "tel" or ac == "tel":
        return "phone"
    return {"given-name": "first_name", "family-name": "last_name", "name": "full_name",
            "postal-code": "postal_code", "country-name": "country", "address-level2": "city"}.get(ac)


def build_values(applicant: dict, packet: dict) -> dict:
    a = dict(applicant)
    v = {k: a.get(k, "") for k in a}
    v["full_name"] = full_name(a)
    v["location"] = ", ".join(x for x in (a.get("city"), a.get("country")) if x)
    for ans in packet.get("answers") or []:
        if ans.get("key") and (ans.get("answer") or "").strip():
            v[ans["key"]] = ans["answer"].strip()
    if packet.get("cover_letter"):
        v["cover_letter"] = packet["cover_letter"]
    return {k: val for k, val in v.items() if val}


def _label(meta: dict) -> str:
    return (meta.get("label") or meta.get("aria") or meta.get("placeholder") or meta.get("name")
            or meta.get("context") or "?")[:80]


async def _fill_step(page, data: dict, values: dict, files: dict, report: dict) -> None:
    for f in data["fields"]:
        loc = page.locator(f'[data-tph-idx="{f["idx"]}"]').first
        label = _label(f)
        if is_sensitive(f):
            report["skipped_sensitive"].append(label)
            continue
        t = f["type"]
        if t == "file":
            def pick(blob: str) -> str | None:
                if re.search(r"resume|\bcv\b|ozgecmis|curriculum", blob):
                    return "cv"
                if re.search(r"cover|on yazi|motivation", blob):
                    return "cover"
                return None

            which = (pick(_norm(" ".join([f["label"], f["aria"], f["name"], f["id"]])))
                     or pick(_norm(f["context"])) or (None if report["uploaded_cv"] else "cv"))
            path = files.get(which) if which else None
            if not path or (which == "cv" and report["uploaded_cv"]) or (which == "cover" and report["uploaded_cover"]):
                continue
            try:
                await safe_fill(loc, str(path), kind="file")
                report["uploaded_cv" if which == "cv" else "uploaded_cover"] = True
                report["filled"].append(label)
            except Exception as exc:
                report["notes"].append(f"Dosya yüklenemedi: {label} ({type(exc).__name__})")
            continue
        if t in ("checkbox", "radio"):
            if f.get("required") and not f["value"]:
                report["unfilled"].append(label)
            continue  # onay kutuları/seçenekler kullanıcıya bırakılır
        if (f.get("value") or "").strip() and f["tag"] != "select":
            continue  # önceden doldurulmuş alanı ezme
        key = match_key(f)
        if key == "cover_letter" and f["tag"] != "textarea" and "cover_letter" in values:
            key = None if len(values["cover_letter"]) > 300 else key
        val = values.get(key) if key else None
        if not val:
            if f.get("required") or key:
                report["unfilled"].append(label)
            continue
        try:
            ok = await safe_fill(loc, val, kind="select" if f["tag"] == "select" else "text")
            if ok:
                report["filled"].append(label)
                if key == "cover_letter":
                    report["cover_letter_used"] = True
            else:
                report["unfilled"].append(label)
        except UnsafeAction:
            report["skipped_sensitive"].append(label)
        except Exception as exc:
            report["notes"].append(f"Doldurulamadı: {label} ({type(exc).__name__})")


def _signature(data: dict) -> tuple:
    return tuple((f["name"], f["id"], f["label"]) for f in data["fields"])


async def fill_form(page, applicant: dict, packet: dict, files: dict | None = None,
                    *, pause: float = 0.6) -> dict:
    """Sayfadaki başvuru formunu doldurur, son adımda durur. Hiçbir zaman göndermez.

    files: {"cv": Path, "cover": Path|None}. Dönüş raporu: state (ready|needs_user|error),
    reason, steps, filled, unfilled, skipped_sensitive, uploaded_cv, notes.
    """
    files = {k: Path(v) for k, v in (files or {}).items() if v and Path(v).exists()}
    values = build_values(applicant, packet)
    report = {"state": "needs_user", "reason": "", "steps": 0, "filled": [], "unfilled": [],
              "skipped_sensitive": [], "uploaded_cv": False, "uploaded_cover": False,
              "cover_letter_used": False, "notes": [], "site": site_of(page.url)}
    last_sig = None
    opened = False
    for _ in range(MAX_STEPS):
        report["steps"] += 1
        scope_sel = await page.evaluate(SCOPE_JS)
        data = await page.evaluate(COLLECT_JS, scope_sel)
        sig = _signature(data)
        if last_sig is not None and sig == last_sig:
            report["reason"] = "Adım ilerlemedi (zorunlu alan ya da doğrulama hatası olabilir); kontrol sende."
            return report
        last_sig = sig
        form_present = data["scoped"] or any(f["type"] != "file" for f in data["fields"])
        await _fill_step(page, data, values, files, report)

        kinds = [(b, classify_button(b["text"])) for b in data["buttons"]]
        if any(k == "submit" for _, k in kinds) and form_present:
            report["state"] = "ready"
            report["reason"] = "Son adımdasın: kontrol edip Başvur'a sen bas."
            return report
        nxt = [b for b, k in kinds if k == "next"]
        if nxt and form_present:
            try:
                await safe_click(page.locator(f'[data-tph-idx="{nxt[0]["idx"]}"]').first, "next",
                                 form_present=True)
            except UnsafeAction as exc:
                report["reason"] = str(exc)
                return report
            await asyncio.sleep(pause)
            continue
        if not scope_sel and not opened:
            opener = [b for b in data["buttons"] if is_open_button(b["text"])]
            if opener:
                opened = True
                try:
                    await safe_click(page.locator(f'[data-tph-idx="{opener[0]["idx"]}"]').first,
                                     "open", form_present=bool(scope_sel))
                except UnsafeAction as exc:
                    report["reason"] = str(exc)
                    return report
                await asyncio.sleep(pause * 2)
                last_sig = None
                continue
        if not form_present:
            report["reason"] = "Başvuru formu bulunamadı (giriş ya da site içi buton gerekebilir); kontrol sende."
        else:
            report["reason"] = "Tanınmayan adım; buton tıklanmadı, kontrol sende."
        return report
    report["reason"] = "Adım sınırına ulaşıldı; kontrol sende."
    return report
