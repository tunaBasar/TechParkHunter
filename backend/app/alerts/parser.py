"""İş alarmı maillerinden ilan bağlantılarını çıkarır (LinkedIn, Indeed, Kariyer.net).

Saf fonksiyonlar: `email.message.Message` alır, ağa çıkmaz.
"""

from __future__ import annotations

import html as html_lib
import re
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
}


@dataclass(frozen=True)
class AlertLink:
    site: str
    external_id: str
    url: str
    title: str = ""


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


def _unwrap(url: str) -> str:
    """Takip yönlendirmelerinde asıl adresi çıkarır (url=/u=/redirect= parametreleri)."""
    u = urlparse(html_lib.unescape(url))
    qs = parse_qs(u.query)
    for key in ("url", "u", "redirect", "target"):
        for v in qs.get(key, []):
            if v.startswith(("http://", "https://")):
                return unquote(v)
    return html_lib.unescape(url)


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
    elif site == "indeed" and "indeed." in host:
        jk = (qs.get("jk") or qs.get("vjk") or [""])[0]
        if re.fullmatch(r"[0-9a-f]{8,}", jk):
            return jk, f"https://{host}/viewjob?jk={jk}"
    elif site == "kariyernet" and host.endswith("kariyer.net"):
        m = re.search(r"/is-ilani/[^?#]*?-(\d{5,})(?:[/?#]|$)", path)
        if m:
            return m.group(1), f"https://www.kariyer.net{path.rstrip('/')}"
    return None


def extract_job_links(msg: Message) -> list[AlertLink]:
    site = sender_site(msg)
    if not site:
        return []
    seen: dict[str, AlertLink] = {}
    for body in html_bodies(msg):
        for a in parse_html(body).find_all("a"):
            href = a.get("href")
            if not href:
                continue
            got = canonical(site, href)
            if not got:
                continue
            ext, url = got
            title = re.sub(r"\s+", " ", a.text()).strip()
            old = seen.get(ext)
            if old is None or (not old.title and title):
                seen[ext] = AlertLink(site, ext, url, title if len(title) > 2 else (old.title if old else ""))
    return list(seen.values())
