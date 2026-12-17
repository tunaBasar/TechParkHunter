"""İlan kaynakları (toplayıcılar).

Her toplayıcı `async def collect(cfg) -> list[JobPosting]` sağlar. Girişsiz
açık kaynaklar (RemoteOK API, We Work Remotely RSS) burada; girişli tarayıcı
gerektirenler (LinkedIn, Indeed, Kariyer.net, Youthall, Jobgether) Faz 2'de
`browser` profiliyle eklenir.
"""

from __future__ import annotations

import asyncio
import html
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

import yaml

from app.ats.engine import fold
from app.jobs.textfix import fix_mojibake
from app.jobs.collectors import BROWSER_COLLECTORS, NeedsLogin, SourceBlocked
from app.jobs.models import ApplyType, JobPosting
from app.utils.logger import get_logger

logger = get_logger(__name__)

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"

DEFAULT_SOURCES = {
    "sources": [
        {"id": "remoteok", "type": "remoteok", "name": "RemoteOK", "enabled": True,
         "tags": ["backend", "java", "golang", "python", "dotnet", "c#", "dev", "engineer"]},
        {"id": "wwr_backend", "type": "rss", "name": "We Work Remotely — Back-End", "enabled": True,
         "url": "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss"},
        {"id": "wwr_fullstack", "type": "rss", "name": "We Work Remotely — Full-Stack", "enabled": True,
         "url": "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss"},
        # LinkedIn yalnız telefonda (sunucu oturumu yok); sunucu kaynağı kapalı kalır.
        {"id": "linkedin", "type": "linkedin", "name": "LinkedIn", "enabled": False,
         "queries": ["backend developer", "java developer", "junior software engineer", "stajyer yazılım"],
         "location": "Türkiye"},
        {"id": "indeed", "type": "indeed", "name": "Indeed", "enabled": False,
         "queries": ["backend developer", "java developer"], "location": "Türkiye"},
        {"id": "kariyernet", "type": "kariyernet", "name": "Kariyer.net", "enabled": False,
         "queries": ["backend developer", "java", "yazılım uzmanı"]},
        {"id": "youthall", "type": "youthall", "name": "Youthall", "enabled": False,
         "queries": ["yazılım", "backend"]},
        {"id": "jobgether", "type": "jobgether", "name": "Jobgether", "enabled": False,
         "queries": ["backend developer"]},
        # Junior kaynakları: liste seviyesi (staj / yeni mezun) kullanıcının arama planından gelir.
        {"id": "techcareer", "type": "techcareer", "name": "Techcareer.net", "enabled": False},
        {"id": "toptalent", "type": "toptalent", "name": "Toptalent", "enabled": False},
        {"id": "anbeankampus", "type": "anbeankampus", "name": "Anbean Kampüs", "enabled": False},
        {"id": "gmail_alerts", "type": "gmail_alerts", "name": "Gmail iş alarmları", "enabled": False,
         "days": 7},
    ],
    # Başlıkta bunlardan biri geçmeyen ilanlar hiç kaydedilmez (pazarlama vb. elenir).
    # Kelime sınırıyla aranır ("intern" "International"ı yakalamaz).
    "title_keywords": [
        "backend", "back-end", "back end", "software", "developer", "engineer", "programmer",
        "java", "spring", "golang", "go", ".net", "c#", "python", "full stack", "fullstack",
        "full-stack", "yazılım", "geliştirici", "mühendis", "mühendisi",
    ],
    "title_exclude": [
        "frontend", "front-end", "ios", "android", "designer", "marketing", "marketer", "sales",
        "recruiter", "data analyst", "qa", "manual test", "devrel", "developer relations",
        "account", "support", "customer", "solutions engineer", "sales engineer",
    ],
}


def sources_path(data_dir: str) -> Path:
    return Path(data_dir) / "settings" / "job_sources.yaml"


def load_sources(data_dir: str) -> dict:
    path = sources_path(data_dir)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(DEFAULT_SOURCES, allow_unicode=True, sort_keys=False),
                        encoding="utf-8")
    cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    # Sonradan eklenen varsayılan kaynakları (kapalı) mevcut dosyaya ekle.
    have = {x["id"] for x in cfg.get("sources", [])}
    missing = [{**x, "enabled": False} for x in DEFAULT_SOURCES["sources"] if x["id"] not in have]
    if missing:
        cfg.setdefault("sources", []).extend(missing)
        path.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return cfg


class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "tr", "ul", "ol", "section"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag == "li":
            self.parts.append("- ")

    def handle_endtag(self, tag):
        if tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def html_to_text(markup: str) -> str:
    parser = _TextExtractor()
    parser.feed(html.unescape(markup or "") if "&lt;" in (markup or "") else (markup or ""))
    text = "".join(parser.parts)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def _word_in(term: str, folded_text: str) -> bool:
    t = re.escape(fold(term).strip())
    left = r"(?<![a-z0-9])" if term[:1].isalnum() else ""
    right = r"(?![a-z0-9])" if term[-1:].isalnum() else ""
    return re.search(left + t + right, folded_text) is not None


def title_allowed(title: str, cfg: dict) -> bool:
    t = fold(title)
    if any(_word_in(x, t) for x in cfg.get("title_exclude", [])):
        return False
    return any(_word_in(x, t) for x in cfg.get("title_keywords", []))


def _fetch(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


# Herkese açık kaynaklar (girişsiz, kişisel olmayan): yanıtları kullanıcılar arasında
# paylaşılır. Aynı URL, SHARED_TTL_S içinde bir kez çekilir ve ortak shared.db'ye yazılır;
# her kullanıcı sonra kendi süzgeci/puanıyla kendi veritabanına alır.
PUBLIC_SOURCE_TYPES = {"remoteok", "rss"}
SHARED_TTL_S = 30 * 60
_fetch_locks: dict[str, asyncio.Lock] = {}


async def fetch_shared(url: str) -> bytes:
    import time as _time

    from app.platform import tenancy

    ctx = tenancy.current_or_none()
    if ctx is not None and ctx.legacy:  # testler / eski tek kullanıcı modu
        return await asyncio.to_thread(_fetch, url)
    tenancy.init_shared()
    lock = _fetch_locks.setdefault(url, asyncio.Lock())
    async with lock:
        with tenancy.shared_connect() as c:
            row = c.execute("SELECT body, fetched_at FROM shared_fetch WHERE url=?", (url,)).fetchone()
        if row and _time.time() - row["fetched_at"] < SHARED_TTL_S:
            return bytes(row["body"])
        body = await asyncio.to_thread(_fetch, url)
        with tenancy.shared_connect() as c:
            c.execute("INSERT INTO shared_fetch (url, body, fetched_at) VALUES (?,?,?) ON CONFLICT(url) "
                      "DO UPDATE SET body=excluded.body, fetched_at=excluded.fetched_at",
                      (url, body, _time.time()))
        return body


def publish_shared_jobs(jobs: list[JobPosting], cfg: dict) -> None:
    """Herkese açık kaynaklardan gelen ilanları ortak ilan dizinine yazar
    (yeni kullanıcıların tohumu)."""
    from app.platform import tenancy

    ctx = tenancy.current_or_none()
    if ctx is not None and ctx.legacy:
        return
    public_ids = {s["id"] for s in cfg.get("sources", []) if s.get("type") in PUBLIC_SOURCE_TYPES}
    rows = [(j.id, j.source, j.model_dump_json(), datetime.now(timezone.utc).isoformat())
            for j in jobs if j.source in public_ids]
    if not rows:
        return
    tenancy.init_shared()
    with tenancy.shared_connect() as c:
        c.executemany("INSERT INTO shared_jobs (id, source, data, collected_at) VALUES (?,?,?,?) "
                      "ON CONFLICT(id) DO UPDATE SET data=excluded.data, collected_at=excluded.collected_at",
                      rows)
        # Ortak dizin büyümesin: 60 günden eski ilanlar düşer.
        c.execute("DELETE FROM shared_jobs WHERE collected_at < datetime('now','-60 days')")


async def collect_remoteok(src: dict, cfg: dict) -> list[JobPosting]:
    raw = json.loads(await fetch_shared("https://remoteok.com/api"))
    wanted = {t.lower() for t in src.get("tags", [])}
    out = []
    for item in raw[1:]:  # ilk eleman kullanım koşulları
        tags = item.get("tags") or []
        if isinstance(tags, str):
            tags = re.findall(r"[\w#.+-]+", tags)
        title = fix_mojibake(item.get("position") or "")
        if wanted and not wanted & {t.lower() for t in tags} and not title_allowed(title, cfg):
            continue
        if not title_allowed(title, cfg):
            continue
        smin, smax = int(item.get("salary_min") or 0), int(item.get("salary_max") or 0)
        out.append(JobPosting(
            source=src["id"], external_id=str(item.get("id")), url=item.get("url", ""),
            title=title, company=fix_mojibake(item.get("company", "")),
            location=fix_mojibake(item.get("location") or "Remote"), remote=True,
            description=fix_mojibake(html_to_text(item.get("description", ""))),
            apply_url=item.get("apply_url") or item.get("url", ""),
            apply_type=ApplyType.EXTERNAL, posted_at=item.get("date"), tags=tags,
            salary=f"${smin:,}–${smax:,}" if smax else "",
        ))
    return out


async def collect_rss(src: dict, cfg: dict) -> list[JobPosting]:
    root = ET.fromstring(await fetch_shared(src["url"]))
    out = []
    for item in root.iter("item"):
        get = lambda tag: (item.findtext(tag) or "").strip()  # noqa: E731
        raw_title = fix_mojibake(get("title"))
        company, _, title = raw_title.partition(": ") if ": " in raw_title else ("", "", raw_title)
        if not title_allowed(title, cfg):
            continue
        region = get("region")
        country = re.sub(r"[^\w\s,.-]", "", get("country")).strip()
        location = ", ".join(x for x in (region, country) if x) or "Remote"
        link = get("link") or get("guid")
        out.append(JobPosting(
            source=src["id"], external_id=get("guid") or link, url=link, title=title,
            company=company, location=location, remote=True,
            description=fix_mojibake(html_to_text(get("description"))), apply_url=link,
            apply_type=ApplyType.EXTERNAL, posted_at=get("pubDate"),
            tags=[t for t in (get("category"), get("type")) if t],
        ))
    return out


async def collect_gmail(src: dict, cfg: dict) -> list[JobPosting]:
    from app.alerts.service import collect_gmail_alerts
    return await collect_gmail_alerts(src, cfg)


COLLECTORS = {"remoteok": collect_remoteok, "rss": collect_rss, "gmail_alerts": collect_gmail,
              **BROWSER_COLLECTORS}

LOGIN_SOURCES = set(BROWSER_COLLECTORS)
PHONE_ONLY_TYPES = {"linkedin"}  # sunucu oturumu kullanılmaz; toplayıcı çalışmaz  # tarayıcı profili gerektiren kaynak türleri


def state_path(data_dir: str) -> Path:
    return Path(data_dir) / "settings" / "job_sources_state.json"


def load_state(data_dir: str) -> dict:
    try:
        return json.loads(state_path(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(data_dir: str, state: dict) -> None:
    path = state_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")


def save_sources(data_dir: str, cfg: dict) -> None:
    sources_path(data_dir).write_text(
        yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")


SOURCE_EDITABLE = {"enabled": bool, "queries": list, "locations": list, "location": str,
                   "max_pages": int, "max_details": int, "max_queries": int,
                   "require_login": bool, "remote_only": bool}


def update_source(data_dir: str, source_id: str, changes: dict) -> dict:
    """Kaynak ayarını günceller. Bilinmeyen alan ya da yanlış tür ValueError verir."""
    cfg = load_sources(data_dir)
    src = next((x for x in cfg["sources"] if x["id"] == source_id), None)
    if src is None:
        raise KeyError(source_id)
    for key, value in changes.items():
        kind = SOURCE_EDITABLE.get(key)
        if kind is None:
            raise ValueError(f"Değiştirilemeyen alan: {key}")
        if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
            raise ValueError(f"{key} alanı {kind.__name__} olmalı")
        if kind is list:
            value = [str(v).strip() for v in value if str(v).strip()]
        if kind is int and not 1 <= value <= 50:
            raise ValueError(f"{key} 1-50 arasında olmalı")
        src[key] = value
    if "enabled" in changes:
        src["user_toggled"] = True  # kullanıcı kararı: telefon kaynağı kapalıysa ilanlar gizlenir
    save_sources(data_dir, cfg)
    return src


def hidden_job_sources(data_dir: str) -> set[str]:
    """Kapalı kaynakların ilanlarındaki `source` değerleri. Kaynak kimliği ilanın `source`udur
    (wwr_fullstack...); telefon ilanları `<id>_phone`. Telefon kaynakları varsayılan kapalıdır
    (sunucu toplamaz), bu yüzden yalnız kullanıcı kapattıysa (`user_toggled`) gizlenir.
    manual/shared ve yapılandırmada olmayan kaynaklar asla gizlenmez."""
    out: set[str] = set()
    for src in load_sources(data_dir).get("sources", []):
        if src.get("enabled"):
            continue
        out.add(src["id"])
        if src.get("user_toggled"):
            out.add(f"{src['id']}_phone")
    out -= {"manual", "shared"}
    return out


def describe_sources(data_dir: str) -> dict:
    """Arayüz için kaynak listesi: ayarlar + oturum durumu + son çalışma."""
    from app.automation.browser import session_state

    cfg = load_sources(data_dir)
    state = load_state(data_dir)
    out = []
    for src in cfg["sources"]:
        item = dict(src)
        needs_browser = src["type"] in LOGIN_SOURCES
        item["needs_browser"] = needs_browser
        if src["type"] in PHONE_ONLY_TYPES:
            item["session"] = "phone_only"
        else:
            item["session"] = session_state(src["type"]) if needs_browser else "not_required"
        item["last_run"] = state.get(src["id"])
        out.append(item)
    return {**cfg, "sources": out}


@dataclass
class CollectReport:
    per_source: dict[str, dict] = field(default_factory=dict)


SOURCE_BUDGET = 90.0  # sn: kaynak başına süre bütçesi (sabit); aşılırsa o ana kadarki ilanlar alınır


async def collect_all(data_dir: str, only: list[str] | None = None, *, skip_detail: set[str] | None = None,
                      recent: bool = False, on_running=None) -> tuple[list[JobPosting], CollectReport]:
    """Kaynakları AYNI ANDA toplar. Her kaynak en çok SOURCE_BUDGET sn; aşılırsa toplayıcı
    durdurulur ve o ana kadar bulduğu ilanlar alınır (rapor `partial: true`).
    `skip_detail`: açıklaması kayıtlı bilinen ilanların id'leri (ayrıntısı yeniden çekilmez);
    `recent`: son arama 24 saatten yeni, tarayıcı kaynakları yalnız ilk sayfaya bakar.
    `on_running(names)`: o an çalışan kaynak adları değişince çağrılır."""
    from app.jobs.collectors.common import partial_sink

    cfg = load_sources(data_dir)
    state = load_state(data_dir)
    report = CollectReport()
    jobs: list[JobPosting] = []
    running: dict[str, str] = {}

    def announce():
        if on_running is not None:
            try:
                on_running(list(running.values()))
            except Exception:  # noqa: BLE001
                pass

    async def one(src: dict) -> list[JobPosting]:
        collector = COLLECTORS[src["type"]]
        run_src = {**src, "_skip_detail": skip_detail or set(), "_recent": recent}
        sink: dict = {}
        partial_sink.set(sink)
        running[src["id"]] = src.get("name") or src["id"]
        announce()
        try:
            found = await asyncio.wait_for(collector(run_src, cfg), timeout=SOURCE_BUDGET)
            report.per_source[src["id"]] = {"status": "ok", "found": len(found)}
            return found
        except asyncio.TimeoutError:
            found = [j for j in sink.values() if isinstance(j, JobPosting) and title_allowed(j.title, cfg)]
            report.per_source[src["id"]] = {"status": "ok", "found": len(found), "partial": True}
            logger.info(f"{src['id']} süre bütçesini aştı; {len(found)} ilan alındı")
            return found
        except NeedsLogin as exc:
            report.per_source[src["id"]] = {"status": "needs_login", "error": str(exc)[:300]}
        except SourceBlocked as exc:
            report.per_source[src["id"]] = {"status": "blocked", "error": str(exc)[:300]}
        except Exception as exc:  # ağ hatası, format değişikliği
            logger.warning(f"{src['id']} toplanamadı: {exc}")
            report.per_source[src["id"]] = {"status": "error", "error": str(exc)[:300]}
        finally:
            running.pop(src["id"], None)
            announce()
            state[src["id"]] = {**report.per_source.get(src["id"], {"status": "error"}),
                                "at": datetime.now(timezone.utc).isoformat()}
        return []

    todo = []
    for src in cfg.get("sources", []):
        if only and src["id"] not in only:
            continue
        if not src.get("enabled") and not only:
            continue
        if src["type"] in PHONE_ONLY_TYPES:
            # Sunucuda oturum yok: LinkedIn yalnız telefondan toplanır (açıkça açılsa bile).
            report.per_source[src["id"]] = {"status": "phone_only",
                                            "reason": "LinkedIn ilanları telefondan toplanır."}
            state[src["id"]] = {**report.per_source[src["id"]], "at": datetime.now(timezone.utc).isoformat()}
            continue
        if not COLLECTORS.get(src["type"]):
            report.per_source[src["id"]] = {"status": "skipped",
                                            "reason": "Bu kaynak türü henüz desteklenmiyor (Faz 2)."}
            continue
        todo.append(src)
    for found in await asyncio.gather(*(one(src) for src in todo)):
        jobs.extend(found)
    save_state(data_dir, state)
    try:
        publish_shared_jobs(jobs, cfg)
    except Exception as exc:  # ortak dizin yazılamasa da kullanıcının toplaması sürer
        logger.warning(f"Ortak ilan dizini yazılamadı: {exc}")
    return jobs, report
