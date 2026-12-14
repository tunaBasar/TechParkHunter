"""İlandan firmanın kendi alan adı: iş sitesi alanları firma alanı sayılmaz."""

import re
from urllib.parse import urlparse

# İş ilanı siteleri, ATS ve toplayıcılar: bunların alanı firmanın logosu değildir.
BOARD_DOMAINS = frozenset({
    "linkedin.com", "indeed.com", "kariyer.net", "greenhouse.io", "lever.co", "ashbyhq.com",
    "workable.com", "remoteok.com", "remoteok.io", "weworkremotely.com", "youthall.com",
    "jobgether.com", "glassdoor.com", "monster.com", "secretcv.com", "yenibiris.com",
    "eleman.net", "indeed.com.tr", "smartrecruiters.com", "myworkdayjobs.com", "workday.com",
    "recruitee.com", "teamtailor.com", "bamboohr.com", "breezy.hr", "jobvite.com", "icims.com",
    "personio.de", "personio.com", "join.com", "pinpointhq.com", "rippling.com", "wellfound.com",
    "angel.co", "ziprecruiter.com", "simplyhired.com", "careerjet.com", "jooble.org", "adzuna.com",
    "google.com", "linktr.ee", "bit.ly", "t.co", "forms.gle", "notion.site", "docs.google.com",
    "dayjob.com", "hired.com", "dice.com", "otta.com", "welcometothejungle.com", "himalayas.app",
    "remotive.com", "remotive.io", "workingnomads.com", "jobicy.com", "arc.dev", "turing.com",
    "toptal.com", "techcareer.net", "toptalent.co", "anbeankampus.co", "anbean.co",
    "coderspace.io", "upwork.com", "freelancer.com", "fiverr.com", "kariyer.gov.tr", "iskur.gov.tr",
})

_HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def normalize_host(raw: str) -> str | None:
    """Küçük harfli geçerli ana makine adı; IP, port, yol ve kimlik bilgisi varsa None."""
    h = (raw or "").strip().lower().rstrip(".")
    if not h or any(c in h for c in "/:@?#\\ _") or not _HOST_RE.match(h):
        return None
    if h.replace(".", "").isdigit():
        return None
    return h


def registrable(host: str) -> str:
    """Basit kayıtlı alan: son iki etiket (com.tr gibi ikinci düzey uzantılarda üç)."""
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in {"com", "org", "net", "gov", "edu", "co"} and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def is_board_host(host: str) -> bool:
    h = host.lower()
    return any(h == d or h.endswith("." + d) for d in BOARD_DOMAINS)


def domain_from_url(url: str | None) -> str | None:
    """URL'den firma alanı (www atılır), iş sitesiyse ya da geçersizse None."""
    try:
        p = urlparse((url or "").strip())
    except ValueError:
        return None
    if p.scheme not in ("http", "https"):
        return None
    try:
        host = normalize_host(p.hostname or "")
    except ValueError:
        return None
    if not host or is_board_host(host):
        return None
    return host[4:] if host.startswith("www.") and normalize_host(host[4:]) else host


def name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower().translate(str.maketrans("çğıöşüâî", "cgiosuai")))


def company_domain(job_company: str, apply_url: str | None,
                   known_sites: dict[str, str] | None = None) -> str | None:
    """Sırayla: apply_url firmanın kendi alanıysa, firma kaydındaki web sitesi (`known_sites`:
    name_key -> website)."""
    d = domain_from_url(apply_url)
    if d:
        return d
    site = (known_sites or {}).get(name_key(job_company))
    d = domain_from_url(site)
    if d:
        return d
    return None
