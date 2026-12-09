"""Kariyer.net alarm ilanlarını herkese açık ilan sayfasından zenginleştirir.

robots.txt kontrol edilir (alınamazsa ya da yol yasaksa çekilmez), ilan başına tek istek,
dürüst User-Agent, kısa zaman aşımı. Başlık, şirket, konum, açıklama JSON-LD JobPosting'den
(yoksa sayfa kalıbından) alınır. Giriş yapılmaz, captcha aşılmaya çalışılmaz.
"""

from __future__ import annotations

import logging
import time
import urllib.request
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from app.jobs.collectors import kariyernet
from app.jobs.collectors.common import clean, ld_location, ldjson_jobposting
from app.jobs.htmlq import parse_html
from app.jobs.models import JobPosting

logger = logging.getLogger(__name__)

UA = "TechParkHunter/1.0 (kisisel is arama yardimcisi)"
ROBOTS_URL = "https://www.kariyer.net/robots.txt"
MAX_BYTES = 1_500_000
MIN_INTERVAL = 3.0  # saniye; art arda çağrılar arasında

_state: dict = {"robots": None, "last": 0.0}


def fetch(url: str, timeout: int = 15) -> bytes | None:
    """Sınırlı GET; hata olursa None. Testler bunu değiştirir."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(MAX_BYTES + 1)[:MAX_BYTES]
    except Exception as exc:  # noqa: BLE001
        logger.info("kariyer.net zenginleştirme: %s alınamadı (%s)", url, exc)
        return None


def reset() -> None:
    _state.update(robots=None, last=0.0)


def robots_allows(url: str) -> bool:
    """robots.txt alınamıyorsa güvenli tarafta kalır (False)."""
    if _state["robots"] is None:
        body = fetch(ROBOTS_URL)
        if body is None:
            return False
        rp = RobotFileParser()
        rp.parse(body.decode("utf-8", "replace").splitlines())
        _state["robots"] = rp
    return _state["robots"].can_fetch(UA, url)


def _wait() -> None:
    gap = MIN_INTERVAL - (time.monotonic() - _state["last"])
    if gap > 0:
        time.sleep(gap)
    _state["last"] = time.monotonic()


def enrich_kariyernet(job: JobPosting) -> JobPosting:
    """Tek istekle ilan ayrıntısı. İzin yoksa/alınamazsa ilan olduğu gibi döner."""
    if job.source != "kariyernet" or urlparse(job.url).netloc.lower() not in ("www.kariyer.net", "kariyer.net"):
        return job
    if not robots_allows(job.url):
        return job
    _wait()
    body = fetch(job.url)
    if not body:
        return job
    html = body.decode("utf-8", "replace")
    out = kariyernet.parse_detail(html, job)
    ld = ldjson_jobposting(parse_html(html))
    upd: dict = {}
    if ld:
        if ld.get("title") and not _real(job.title):
            upd["title"] = clean(ld["title"])
        org = (ld.get("hiringOrganization") or {}).get("name")
        if org and not job.company:
            upd["company"] = clean(org)
        loc = ld_location(ld)
        if loc and not job.location:
            upd["location"] = loc
    return out.model_copy(update=upd) if upd else out


def _real(title: str) -> bool:
    from app.alerts.service import has_real_title
    return has_real_title(title)
