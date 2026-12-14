"""İş alarmı maillerinden ilan bağlantılarını çıkarır (LinkedIn, Indeed, Kariyer.net).

Saf fonksiyonlar: `email.message.Message` alır, ağa çıkmaz.
"""

from __future__ import annotations

import base64
import html as html_lib
import json
import re
import zlib
from dataclasses import dataclass
from email.message import Message
from email.utils import parseaddr
from urllib.parse import parse_qs, unquote, urlparse

from app.jobs.htmlq import parse_html

SENDER_SITES = {
    "linkedin.com": "linkedin",
    "indeed.com": "indeed",
    "indeedemail.com": "indeed",
    "kariyer.net": "kariyernet",
    "youthall.com": "youthall",
}


@dataclass(frozen=True)
class AlertLink:
    site: str
    external_id: str
    url: str
    title: str = ""
    company: str = ""
    location: str = ""


_CTA_RX = re.compile(
    r"^\W*(?:(?:ilan[ıi]|iş[ıi]|ilan detay[ıi]?|detay(?:lar[ıi])?|pozisyon[u]?|job|this job|jobs?|details?)"
    r"\s*(?:g[öo]r(?:[üu]nt[üu]le)?|incele|a[çc])?"
    r"|view(?:\s+(?:this\s+)?(?:job|details?|all(?:\s+jobs?)?|more))?"
    r"|see\s+(?:this\s+)?(?:job|details?|all(?:\s+jobs?)?|more)|apply(?:\s+now)?|easy apply"
    r"|ba[şs]vur(?:\s*(?:\w+))?|hemen ba[şs]vur|kolay ba[şs]vuru?|detaylar[ıi]\s*g[öo]r|detay\s*g[öo]r"
    r"|detaylar?|incele|g[öo]r[üu]nt[üu]le|tümünü gör|daha fazla(?: g[öo]r)?|devam|click here|buraya t[ıi]kla"
    r"|ilanlar[ıi]\s*g[öo]r|t[üu]m ilanlar[ıi]?\s*g[öo]r|see more jobs|view more jobs)\W*$", re.I)


def is_cta(text: str) -> bool:
    """Bağlantı metni ilan başlığı değil, eylem çağrısı mı ("İlanı görüntüle", "View job"...)?"""
    t = re.sub(r"\s+", " ", text or "").strip()
    return not t or len(t) <= 2 or bool(_CTA_RX.match(t))


def sender_site(msg: Message) -> str | None:
    addr = parseaddr(str(msg.get("From", "")))[1].lower()
    host = addr.rsplit("@", 1)[-1]
    for dom, site in SENDER_SITES.items():
        if host == dom or host.endswith("." + dom):
            return site
    return None


def html_bodies(msg: Message) -> list[str]:
    out = []
    for part in msg.walk():
        if part.get_content_type() == "text/html":
            payload = part.get_payload(decode=True) or b""
            out.append(payload.decode(part.get_content_charset() or "utf-8", "replace"))
    return out


_SCHEMELESS_RX = re.compile(r"^(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,}/", re.I)
_MAX_UNWRAP = 4


def _b64(text: str) -> bytes:
    text = text.replace("_s_l_", "/").replace("_p_l_", "+")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _decode_indeed_cts(url: str) -> str | None:
    """cts.indeed.com/v3/<gzip+base64url JSON {"u": asıl adres}>. Kesik veriden de ilk alan okunur."""
    parts = urlparse(url).path.split("/")
    if len(parts) < 3 or not parts[1].startswith("v"):
        return None
    try:
        raw = zlib.decompressobj(31).decompress(_b64(parts[2]))
    except Exception:
        return None
    m = re.search(rb'"u"\s*:\s*"((?:[^"\\]|\\.)*)', raw)
    if not m:
        return None
    try:
        return json.loads(b'"' + m.group(1) + b'"')
    except Exception:
        return m.group(1).decode("utf-8", "replace")


def _decode_kariyer_link(url: str) -> str | None:
    """link.kariyer.net/p/te/cl/<adres, '/' yerine _s_l_>/<imza>: adres açık yazılıdır.
    /p/be/cl/<uuid>/<şifreli> biçimi opaktır (çözülemez)."""
    parts = urlparse(url).path.split("/")
    if len(parts) >= 5 and parts[2] == "te" and parts[3] == "cl":
        target = unquote(parts[4].replace("_s_l_", "/").replace("_p_l_", "+"))
        if re.match(r"^https?:/", target):
            return target if "://" in target else target.replace(":/", "://", 1)
    return None


def _decode_mandrill(url: str) -> str | None:
    """mandrillapp.com/track/click/<id>/<host>?p=<base64 JSON>: iç JSON'da `url` bulunur."""
    qs = parse_qs(urlparse(url).query)
    p = (qs.get("p") or [""])[0]
    try:
        outer = json.loads(_b64(p))
        inner = json.loads(outer["p"]) if isinstance(outer.get("p"), str) else {}
    except Exception:
        return None
    target = inner.get("url")
    return target if isinstance(target, str) and target.startswith(("http://", "https://")) else None


def _unwrap(url: str) -> str:
    """İzleme/yönlendirme bağlantılarında asıl adresi çıkarır. Ağa çıkmaz."""
    url = html_lib.unescape(url or "").strip().rstrip(">")
    for _ in range(_MAX_UNWRAP):
        if "://" not in url and _SCHEMELESS_RX.match(url):
            url = "https://" + url
        u = urlparse(url)
        host = u.netloc.lower()
        nxt = None
        if host == "cts.indeed.com":
            nxt = _decode_indeed_cts(url)
        elif host == "link.kariyer.net":
            nxt = _decode_kariyer_link(url)
        elif host == "mandrillapp.com":
            nxt = _decode_mandrill(url)
        if nxt is None:
            qs = parse_qs(u.query)
            for key in ("url", "u", "redirect", "target"):
                for v in qs.get(key, []):
                    if v.startswith(("http://", "https://")):
                        nxt = unquote(v)
                        break
                if nxt:
                    break
        if not nxt or nxt == url:
            break
        url = nxt
    return url


def canonical(site: str, url: str) -> tuple[str, str] | None:
    """(external_id, kanonik url) ya da ilan bağlantısı değilse None."""
    url = _unwrap(url)
    u = urlparse(url)
    host, path, qs = u.netloc.lower(), u.path, parse_qs(u.query)
    if site == "linkedin" and host.endswith("linkedin.com"):
        m = re.search(r"/jobs/view/(?:[^/?]*-)?(\d{6,})", path)
        if m:
            return m.group(1), f"https://www.linkedin.com/jobs/view/{m.group(1)}/"
        cj = qs.get("currentJobId", [""])[0]
        if cj.isdigit():
            return cj, f"https://www.linkedin.com/jobs/view/{cj}/"
    elif site == "indeed" and re.search(r"(^|\.)indeed\.com$", host) and not host.startswith(
            ("apply.", "subscriptions.", "secure.", "match.", "profile.", "support.")):
        jk = (qs.get("jk") or qs.get("vjk") or [""])[0]
        if re.fullmatch(r"[0-9a-f]{8,}", jk):
            return jk, f"https://{host}/viewjob?jk={jk}"
    elif site == "kariyernet" and host.endswith("kariyer.net") and host != "link.kariyer.net":
        m = re.search(r"/is-ilani/(?:[^?#]*?-)?(\d{5,})(?:[/?#]|$)", path)
        if m:
            return m.group(1), f"https://www.kariyer.net{path.rstrip('/')}"
    elif site == "youthall" and host.endswith("youthall.com"):
        segs = [x for x in path.split("/") if x]
        if segs and segs[0] in ("tr", "en"):
            segs = segs[1:]
        if len(segs) >= 2 and re.search(r"_\d+$", segs[-1]) and segs[0] not in _YOUTHALL_NON_JOB:
            ext = "/".join(segs)
            return ext, f"https://www.youthall.com/tr/{ext}/"
    elif site == "techcareer" and host.endswith("techcareer.net"):
        m = re.fullmatch(r"/(?:en/)?jobs/detail/([a-z0-9-]*-\d{5,})/?", path)
        if m:
            return m.group(1), f"https://www.techcareer.net/jobs/detail/{m.group(1)}"
    elif site == "toptalent" and host.endswith("toptalent.co"):
        m = re.fullmatch(r"/([a-z0-9-]+-\d{5,})/?", path)
        if m:
            return m.group(1), f"https://toptalent.co/{m.group(1)}"
    elif site == "anbeankampus" and host.endswith("anbeankampus.co"):
        segs = [x for x in path.split("/") if x]
        if (len(segs) == 2 and segs[0] not in _ANBEAN_NON_JOB
                and all(re.fullmatch(r"[a-z0-9-]+", s) for s in segs)):
            ext = "/".join(segs)
            return ext, f"https://anbeankampus.co/{ext}/"
    return None


# Anbean Kampüs ilanı /<firma>/<ilan>/; bu ilk bölümler ilan değil.
_ANBEAN_NON_JOB = {"blog", "ilanlar", "meslek-testi", "etkinlikler", "sirketler", "sertifika", "panel",
                   "accounts", "giris", "kayitol", "popups", "api", "content", "user", "payments",
                   "ogrenci-indirimleri", "universite-taban-puanlari", "universite-burslari",
                   "online-sertifika-programlari", "sirketler-icin", "cdn-cgi"}
_YOUTHALL_NON_JOB = {"jobs", "blog", "events", "etkinlik", "youth", "company", "about", "login", "signup"}

APPLY_SUBJECT_RX = re.compile(r"^\s*(indeed başvuru|indeed apply|indeed application)\b", re.I)
_ALERT_SUBJECT_RX = re.compile(r"\b(ilan|iş fırsat|iş alarm|yeni iş|job alert|jobs? (for you|matching)|pozisyon)", re.I)
_NOT_ALERT_SUBJECT_RX = re.compile(r"(doğum gün|giriş|doğrulama|hoş geldin|şifre|cihaz)", re.I)
_JOBISH_PATH_RX = re.compile(r"/(is-ilani|ilan|jobs/view|viewjob|rc/clk|pagead/clk)\b", re.I)


@dataclass
class MailAnalysis:
    site: str | None
    kind: str  # "alert" | "apply_confirmation" | "unrecognized" | "marketing" | "other_sender"
    links: list[AlertLink]
    subject: str = ""


def _hrefs(msg: Message):
    for body in html_bodies(msg):
        for a in parse_html(body).find_all("a"):
            href = a.get("href")
            if href:
                yield href, re.sub(r"\s+", " ", a.text()).strip(), a


_NOISE_RX = re.compile(
    r"^(yeni|new|sponsorlu|sponsored|öne çıkan|promoted|kolay başvuru|easily apply|aktif olarak işe alım|"
    r"\d+\s*(saat|gün|dakika|hour|day|minute|hafta|week)\w*\s*(önce|ago)?|bugün|dün|today|yesterday)\b", re.I)


def _card_fields(site: str, a, link_text: str) -> tuple[str, str, str]:
    """Bağlantının bulunduğu ilan kartından (aynı ilana ait en geniş kap) başlık/şirket/konum.
    Bağlantı metni CTA ise başlık kart içindeki ilk anlamlı metindir; yoksa boş döner."""
    card = a
    while card.parent is not None and card.parent.tag not in ("body", "html", "#root", "#document"):
        ids = set()
        for x in card.parent.find_all("a"):
            got = canonical(site, x.get("href") or "")
            if got:
                ids.add(got[0])
        if len(ids) != 1:
            break
        card = card.parent
    frags: list[str] = []
    for n in card.iter():
        if n.tag == "#text":
            t = re.sub(r"\s+", " ", html_lib.unescape(n.data or "")).strip()
            if t and t not in frags:
                frags.append(t)
    frags = [t for t in frags if not is_cta(t) and not _NOISE_RX.match(t) and len(t) <= 120]
    title = "" if is_cta(link_text) else link_text
    rest = [t for t in frags if t != title]
    if not title:
        if not rest:
            return "", "", ""
        title, rest = rest[0], rest[1:]
    elif link_text in frags:
        rest = frags[frags.index(link_text) + 1:]
    if len(frags) > 12:  # kart değil tüm mektup: şirket/konum tahmini güvenilmez
        return title[:200], "", ""
    company = rest[0] if rest else ""
    location = rest[1] if len(rest) > 1 else ""
    if len(company) > 80 or "@" in company:
        company = ""
    if len(location) > 80 or "@" in location:
        location = ""
    return title[:200], company, location


def analyze(msg: Message) -> MailAnalysis:
    """Mektubu sınıflandırır: ilan alarmı / başvuru onayı (ilan sayılmaz, ileride başvuru
    geçmişine bağlanacak) / kalıba uymayan ama ilan içerdiği anlaşılan / pazarlama-bülten."""
    site = sender_site(msg)
    subject = str(msg.get("Subject", ""))
    if not site:
        return MailAnalysis(None, "other_sender", [], subject)
    addr = parseaddr(str(msg.get("From", "")))[1].lower()
    if site == "indeed" and (addr.startswith("indeedapply@") or APPLY_SUBJECT_RX.match(subject)):
        return MailAnalysis(site, "apply_confirmation", [], subject)
    seen: dict[str, AlertLink] = {}
    jobish = False
    for href, text, node in _hrefs(msg):
        got = canonical(site, href)
        if not got:
            if _JOBISH_PATH_RX.search(urlparse(_unwrap(href)).path or ""):
                jobish = True
            continue
        ext, url = got
        title, company, location = _card_fields(site, node, text)
        old = seen.get(ext)
        if old is None:
            seen[ext] = AlertLink(site, ext, url, title, company, location)
        else:
            seen[ext] = AlertLink(site, ext, old.url, old.title or title, old.company or company,
                                  old.location or location)
    if seen:
        return MailAnalysis(site, "alert", list(seen.values()), subject)
    if jobish or (_ALERT_SUBJECT_RX.search(subject) and not _NOT_ALERT_SUBJECT_RX.search(subject)):
        return MailAnalysis(site, "unrecognized", [], subject)
    return MailAnalysis(site, "marketing", [], subject)


def extract_job_links(msg: Message) -> list[AlertLink]:
    return analyze(msg).links
