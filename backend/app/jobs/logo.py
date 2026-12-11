"""Firma logosu: yalnız firmanın kendi sitesinden favicon, SSRF korumalı, ortak önbellekli."""

import asyncio
import hashlib
import ipaddress
import json
import re
import socket
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx

from app.jobs.company_domain import normalize_host
from app.platform import tenancy

MAX_BYTES = 200 * 1024
TIMEOUT = 5.0
MAX_REDIRECTS = 3
POSITIVE_TTL = 30 * 86400
NEGATIVE_TTL = 86400
_LINK_RE = re.compile(r"<link\b[^>]*>", re.I)
_ATTR_RE = re.compile(r'([a-zA-Z-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')


def ip_is_public(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_global and not (a.is_multicast or a.is_loopback or a.is_link_local or a.is_private
                                or a.is_reserved or a.is_unspecified)


async def resolve(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({i[4][0] for i in infos})


async def http_get(url: str, limit: int, timeout: float) -> tuple[int, dict, bytes]:
    """Tek istek, yönlendirme izlemez, en çok `limit`+1 bayt okur."""
    async with httpx.AsyncClient(follow_redirects=False, timeout=timeout,
                                 headers={"User-Agent": "Mozilla/5.0 TechParkHunter-logo"}) as c:
        async with c.stream("GET", url) as r:
            body = b""
            async for chunk in r.aiter_bytes():
                body += chunk
                if len(body) > limit:
                    break
            return r.status_code, {k.lower(): v for k, v in r.headers.items()}, body


def _allowed_hosts(domain: str) -> set[str]:
    base = domain[4:] if domain.startswith("www.") else domain
    return {base, "www." + base}


async def _safe_get(url: str, domain: str, limit: int, deadline: float):
    """Yönlendirmeleri elle izler (en çok 3). Her adımda: şema http/https, ana makine alan adının
    kendisi ya da www'si, port yok, DNS sonucunun tümü genel IP."""
    allowed = _allowed_hosts(domain)
    for _ in range(MAX_REDIRECTS + 1):
        p = urlparse(url)
        try:
            port = p.port
        except ValueError:
            return None
        host = (p.hostname or "").lower()
        if p.scheme not in ("http", "https") or host not in allowed or port or p.username:
            return None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        try:
            ips = await asyncio.wait_for(resolve(host), remaining)
        except Exception:
            return None
        if not ips or not all(ip_is_public(i) for i in ips):
            return None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        try:
            status, headers, body = await asyncio.wait_for(http_get(url, limit, remaining), remaining)
        except Exception:
            return None
        if status in (301, 302, 303, 307, 308) and headers.get("location"):
            url = urljoin(url, headers["location"])
            continue
        return status, headers, body, url
    return None


def _icon_links(html: str, base: str) -> list[str]:
    out: list[tuple[int, str]] = []
    for tag in _LINK_RE.findall(html):
        at = {m.group(1).lower(): (m.group(2) or m.group(3) or "") for m in _ATTR_RE.finditer(tag)}
        rel = at.get("rel", "").lower().split()
        href = at.get("href", "").strip()
        if not href or "icon" not in " ".join(rel):
            continue
        rank = 0 if "apple-touch-icon" in rel else 1
        out.append((rank, urljoin(base, href)))
    return [u for _, u in sorted(out, key=lambda t: t[0])][:4]


def _sniff_image(body: bytes) -> bool:
    return (body[:8] == b"\x89PNG\r\n\x1a\n" or body[:3] == b"\xff\xd8\xff" or body[:4] in (b"GIF8", b"\x00\x00\x01\x00")
            or (body[:4] == b"RIFF" and body[8:12] == b"WEBP"))


async def _image(url: str, domain: str, deadline: float):
    r = await _safe_get(url, domain, MAX_BYTES, deadline)
    if not r:
        return None
    status, headers, body, _ = r
    ctype = headers.get("content-type", "").split(";")[0].strip().lower()
    if status != 200 or not ctype.startswith("image/") or "svg" in ctype:
        return None
    if not body or len(body) > MAX_BYTES:
        return None
    if not _sniff_image(body):
        return None
    return body, ctype


async def fetch_logo(domain: str) -> tuple[bytes, str] | None:
    """`domain` normalize edilmiş olmalı. Bulunamazsa None."""
    deadline = time.monotonic() + TIMEOUT
    seen: set[str] = set()
    for host in (domain, "www." + domain if not domain.startswith("www.") else None):
        if not host:
            continue
        for scheme in ("https", "http"):
            base = f"{scheme}://{host}/"
            cands: list[str] = []
            page = await _safe_get(base, domain, MAX_BYTES, deadline)
            if page and page[0] == 200 and "html" in page[1].get("content-type", "html").lower():
                cands += _icon_links(page[2].decode("utf-8", "ignore"), page[3])
            cands += [urljoin(base, "/apple-touch-icon.png"), urljoin(base, "/favicon.ico")]
            for u in cands:
                if u in seen:
                    continue
                seen.add(u)
                got = await _image(u, domain, deadline)
                if got:
                    return got
            if page is not None:
                break  # bu ana makine yanıt verdi: şemayı değiştirmeyi deneme
    return None


# ---- önbellek ---------------------------------------------------------------

def cache_dir() -> Path:
    return tenancy.root_data_dir() / "logos"


def _key(domain: str) -> str:
    return hashlib.sha1(domain.encode()).hexdigest()[:24]


def cache_read(domain: str, now: float | None = None):
    """('hit', bytes, ctype) | ('miss',) | None (önbellekte yok ya da süresi dolmuş)."""
    now = time.time() if now is None else now
    meta = cache_dir() / f"{_key(domain)}.json"
    try:
        m = json.loads(meta.read_text())
        if m["ok"]:
            if now - m["ts"] < POSITIVE_TTL:
                return ("hit", (cache_dir() / f"{_key(domain)}.img").read_bytes(), m["ctype"])
        elif now - m["ts"] < NEGATIVE_TTL:
            return ("miss",)
    except (OSError, ValueError, KeyError):
        pass
    return None


def cache_write(domain: str, got: tuple[bytes, str] | None) -> None:
    d = cache_dir()
    d.mkdir(parents=True, exist_ok=True)
    k = _key(domain)
    if got:
        (d / f"{k}.img").write_bytes(got[0])
    (d / f"{k}.json").write_text(json.dumps({"domain": domain, "ok": bool(got), "ts": time.time(),
                                             "ctype": got[1] if got else ""}))


async def get_logo(raw_domain: str):
    """('invalid',) | ('hit', bytes, ctype) | ('miss',)."""
    domain = normalize_host(raw_domain)
    if not domain:
        return ("invalid",)
    cached = cache_read(domain)
    if cached:
        return cached
    got = await fetch_logo(domain)
    cache_write(domain, got)
    return ("hit", got[0], got[1]) if got else ("miss",)
