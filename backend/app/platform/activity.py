"""Yapay zekanın bugün ne yaptığı: `GET /api/activity/today` özeti ve küçük olay günlüğü.

Sayılar mevcut tablolardan türetilir (ilan değerlendirmeleri, paketler, başvurular, onay
kuyruğu). Yalnız otomatik paket kararları `activity_log` tablosuna yazılır (günlük sınır
buradan sayılır). Gün sınırı Europe/Istanbul.
"""

from __future__ import annotations

import json
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.platform.db import connect

TZ = ZoneInfo("Europe/Istanbul")
MAX_ITEMS = 20

CREATE_SQL = """
CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    job_id TEXT DEFAULT '',
    text TEXT DEFAULT '',
    at TEXT NOT NULL
);
"""


def init() -> None:
    with connect() as c:
        c.execute(CREATE_SQL)
        c.execute("CREATE INDEX IF NOT EXISTS idx_activity_kind_at ON activity_log(kind, at)")


def day_bounds(now: datetime | None = None) -> tuple[str, str, str]:
    """(bugünün Istanbul tarihi, UTC başlangıç, UTC bitiş) ISO dizgileri."""
    now = (now or datetime.now(timezone.utc)).astimezone(TZ)
    start = datetime.combine(now.date(), time.min, TZ)
    end = start + timedelta(days=1)
    f = lambda d: d.astimezone(timezone.utc).isoformat()  # noqa: E731
    return now.date().isoformat(), f(start), f(end)


def record(kind: str, text: str = "", job_id: str = "") -> None:
    init()
    with connect() as c:
        c.execute("INSERT INTO activity_log (kind, job_id, text, at) VALUES (?,?,?,?)",
                  (kind, job_id, text, datetime.now(timezone.utc).isoformat()))


SITE_COLLECT_KEY = "site_last_collect"
# Büyük "I" Latin adlarda (LinkedIn) ince okunur.
_BACK_VOWELS, _FRONT_VOWELS, _HARD = "aıouAOU", "eiöüEİIÖÜ", "fstkçşhpFSTKÇŞHP"


def ablative(name: str) -> str:
    """"LinkedIn" -> "LinkedIn'den", "RemoteOK" -> "RemoteOK'tan" (büyük ünlü ve ünsüz uyumu)."""
    word = (name or "").strip()
    vowel = next((ch for ch in reversed(word) if ch in _BACK_VOWELS + _FRONT_VOWELS), "e")
    suffix = "dan" if vowel in _BACK_VOWELS else "den"
    if word[-1:] in _HARD:
        suffix = "t" + suffix[1:]
    return f"{word}'{suffix}"


def record_collect(by_label: dict[str, int], by_site: dict[str, dict] | None = None) -> None:
    """Toplama olayı: kaynak etiketine göre yeni ilan sayıları (activity_log `collect_counts`)
    ve site başına son toplama ({at, found, new}, ayar `site_last_collect`)."""
    from app.platform.settings import get_setting, set_setting

    record("collect_counts", json.dumps({k: int(v) for k, v in by_label.items()}, ensure_ascii=False))
    if by_site:
        now = datetime.now(timezone.utc).isoformat()
        data = dict(get_setting(SITE_COLLECT_KEY, {}) or {})
        for site, c in by_site.items():
            data[site] = {"at": now, "found": int(c.get("found", 0)), "new": int(c.get("new", 0))}
        set_setting(SITE_COLLECT_KEY, data)


def site_last_collect() -> dict:
    from app.platform.settings import get_setting

    try:
        return dict(get_setting(SITE_COLLECT_KEY, {}) or {})
    except Exception:  # noqa: BLE001
        return {}


def _collect_counts_today(start: str, end: str) -> tuple[dict[str, int], str | None]:
    init()
    with connect() as c:
        rows = c.execute("SELECT text, at FROM activity_log WHERE kind='collect_counts' AND at>=? AND at<? "
                         "ORDER BY at", (start, end)).fetchall()
    totals: dict[str, int] = {}
    last = None
    for r in rows:
        try:
            d = json.loads(r["text"] or "{}")
        except ValueError:
            continue
        for k, v in d.items():
            totals[k] = totals.get(k, 0) + int(v or 0)
        last = r["at"]
    return totals, last


def collected_text(totals: dict[str, int]) -> str:
    parts = [f"{ablative(k)} {v}" for k, v in sorted(totals.items(), key=lambda kv: -kv[1]) if v > 0]
    return (", ".join(parts) + " ilan geldi") if parts else ""


def count_today(kind: str, now: datetime | None = None) -> int:
    init()
    _, start, end = day_bounds(now)
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM activity_log WHERE kind=? AND at>=? AND at<?",
                         (kind, start, end)).fetchone()[0]


def provider_info() -> dict | None:
    """Değerlendirmeyi yapan sağlayıcı: {label, ok}; atanmamışsa None."""
    from app.ai.providers.registry import get_registry

    try:
        reg = get_registry()
        pid = reg.routing().get("evaluate")
        rec = reg.get(pid) if pid else None
    except Exception:  # noqa: BLE001
        return None
    if not rec:
        return None
    until = rec.get("limited_until")
    if until:
        from app.ai.providers.base import vendor_genitive

        return {"label": rec["label"], "ok": False, "resets_at": until,
                "note": f"{vendor_genitive(rec['type'])} kullanım sınırı doldu, "
                        f"{_to_local_hhmm(until)}'da devam edecek."}
    if rec.get("status") == "error":
        from app.ai.providers.base import vendor_name

        return {"label": rec["label"], "ok": False,
                "note": f"{vendor_name(rec['type'])} bağlantısında sorun var."}
    return {"label": rec["label"], "ok": True}


def _to_local_hhmm(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).astimezone(TZ).strftime("%H:%M")
    except ValueError:
        return ""


def _last_collect_at() -> str | None:
    from app.config import settings
    from app.jobs.sources import load_state

    try:
        times = [v.get("at") for v in load_state(settings.DATA_DIR).values()
                 if isinstance(v, dict) and v.get("status") == "ok" and v.get("at")]
    except Exception:  # noqa: BLE001
        return None
    return max(times) if times else None


def _today_jobs(start: str, end: str) -> list[dict]:
    from app.platform import db as platform_db

    try:
        with connect(platform_db.default_db_path()) as c:
            rows = c.execute(
                "SELECT id, company, title, ai_eval FROM jobs "
                "WHERE json_extract(ai_eval,'$.evaluated_at') >= ? AND json_extract(ai_eval,'$.evaluated_at') < ?",
                (start, end)).fetchall()
    except Exception:  # jobs tablosu henüz yok
        return []
    out = []
    for r in rows:
        try:
            ev = json.loads(r["ai_eval"] or "{}")
        except ValueError:
            ev = {}
        out.append({"id": r["id"], "company": r["company"] or "", "title": r["title"] or "", "eval": ev})
    return out


def today(now: datetime | None = None) -> dict:
    from app.apply import packets
    from app.outreach import store as outreach
    from app.platform import applications

    date, start, end = day_bounds(now)
    prov = provider_info()
    who = prov["label"] if prov else "Yapay zeka"
    items: list[dict] = []

    from app.jobs.prefilter import is_prefilter_eval

    all_jobs = _today_jobs(start, end)
    jobs = [j for j in all_jobs if not is_prefilter_eval(j["eval"])]
    prefiltered = [j for j in all_jobs if is_prefilter_eval(j["eval"])]
    if prefiltered:
        items.append({"kind": "prefiltered", "text": f"Ön süzgeç {len(prefiltered)} ilanı eledi",
                      "at": max(j["eval"].get("evaluated_at", "") for j in prefiltered)})
    recommended = [j for j in jobs if j["eval"].get("decision") == "apply"]
    if jobs:
        last = max(j["eval"].get("evaluated_at", "") for j in jobs)
        items.append({"kind": "evaluated", "text": f"{who} {len(jobs)} ilanı değerlendirdi", "at": last})
    for j in recommended[:5]:
        items.append({"kind": "recommended", "job_id": j["id"], "at": j["eval"].get("evaluated_at", ""),
                      "text": f"{who} {j['company'] or j['title']} ilanını önerdi"})

    packets.init()
    with connect() as c:
        prow = c.execute("SELECT * FROM packets WHERE (created_at>=? AND created_at<?) "
                         "OR (updated_at>=? AND updated_at<?) OR (applied_at>=? AND applied_at<?) "
                         "ORDER BY updated_at DESC", (start, end, start, end, start, end)).fetchall()
    ready = generating = 0
    applied_jobs: set[str] = set()
    for p in prow:
        name = p["company"] or p["title"] or "Bir"
        if p["status"] == "ready":
            ready += 1
            items.append({"kind": "packet_ready", "job_id": p["job_id"], "at": p["updated_at"] or p["created_at"],
                          "text": f"{name} ilanı için CV hazır"})
        elif p["status"] == "generating":
            generating += 1
            items.append({"kind": "packet_generating", "job_id": p["job_id"], "at": p["created_at"],
                          "text": f"{who} {name} ilanı için CV hazırlıyor"})
        if p["applied_at"] and start <= p["applied_at"] < end:
            applied_jobs.add(p["job_id"])
            items.append({"kind": "applied", "job_id": p["job_id"], "at": p["applied_at"],
                          "text": f"{name} ilanına başvuruldu"})
    applications.init()
    for a in applications.list_applications():
        if (a.get("applied_at") or "").startswith(date):
            ref = a.get("source_ref") or ""
            jid = ref[4:] if ref.startswith("job:") else ""
            if jid and jid in applied_jobs:
                continue
            applied_jobs.add(jid or ref or a.get("company", "") + a.get("position", ""))
            items.append({"kind": "applied", "job_id": jid, "at": f"{date}T12:00:00+03:00",
                          "text": f"{a.get('company') or 'Bir firmaya'} başvurusu kaydedildi"})
    applied = len(applied_jobs)

    pending = len(outreach.list_items(statuses=("draft",)))
    last_collect = _last_collect_at()
    if pending:
        items.append({"kind": "approvals", "at": datetime.now(timezone.utc).isoformat(),
                      "text": f"{pending} öğe onayını bekliyor"})
    totals, counts_at = _collect_counts_today(start, end)
    text = collected_text(totals)
    if text:
        at = max(x for x in (counts_at, last_collect) if x)
        items.append({"kind": "collected", "at": at, "text": text})
    elif last_collect and start <= last_collect < end:
        items.append({"kind": "collected", "at": last_collect,
                      "text": f"Yeni ilanlar {_to_local_hhmm(last_collect)}'de toplandı"})
    items.sort(key=lambda i: i.get("at") or "", reverse=True)
    items = [{k: v for k, v in i.items() if not (k == "job_id" and not v)} for i in items[:MAX_ITEMS]]
    return {"date": date, "provider": prov, "evaluated": len(jobs), "recommended": len(recommended),
            "prefiltered": len(prefiltered),
            "packets_ready": ready, "packets_generating": generating, "applied": applied,
            "pending_approvals": pending, "last_collect_at": last_collect, "items": items}
