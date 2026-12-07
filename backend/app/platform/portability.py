"""Dışa/içe aktarma (zip). Sırlar asla girmez."""

from __future__ import annotations

import io
import json
import re
import zipfile
from typing import Callable

from app.platform import applications as apps
from app.platform.db import connect
from app.platform.settings import all_settings, set_setting

SENSITIVE = re.compile(r"(secret|password|passwd|token|api_?key|private|cookie)", re.I)
MAX_IMPORT_BYTES = 50 * 1024 * 1024

# name -> (exporter() -> {dosya_adı: bytes}, importer({dosya_adı: bytes}) -> int)
_sections: dict[str, tuple[Callable[[], dict[str, bytes]], Callable[[dict[str, bytes]], int]]] = {}


def register_section(name: str, exporter, importer) -> None:
    """core-ai gibi hatlar Arama Profili / Hayat Belgesi için kayıt yapar.
    Dosyalar zip'te `<name>/<dosya_adı>` olarak durur."""
    _sections[name] = (exporter, importer)


def _jobs_rows() -> list[dict]:
    with connect() as c:
        try:
            return [dict(r) for r in c.execute("SELECT * FROM jobs")]
        except Exception:
            return []


def _import_jobs(rows: list[dict]) -> int:
    from app.jobs.models import CREATE_JOBS_SQL
    n = 0
    with connect() as c:
        c.execute(CREATE_JOBS_SQL)
        cols = {r["name"] for r in c.execute("PRAGMA table_info(jobs)")}
        for r in rows:
            r = {k: v for k, v in r.items() if k in cols}
            if not r.get("id"):
                continue
            cur = c.execute(f"INSERT OR IGNORE INTO jobs ({','.join(r)}) VALUES ({','.join('?' * len(r))})",
                            list(r.values()))
            n += cur.rowcount
    return n


def build_export() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        safe = {k: v for k, v in all_settings().items() if not SENSITIVE.search(k)}
        z.writestr("settings.json", json.dumps(safe, ensure_ascii=False, indent=2))
        z.writestr("applications.json", json.dumps(apps.list_applications(), ensure_ascii=False))
        z.writestr("jobs.json", json.dumps(_jobs_rows(), ensure_ascii=False, default=str))
        for name, (exp, _imp) in _sections.items():
            for fname, data in exp().items():
                z.writestr(f"{name}/{fname.lstrip('/')}", data)
    return buf.getvalue()


def import_zip(raw: bytes) -> dict:
    if len(raw) > MAX_IMPORT_BYTES:
        raise ValueError("Dosya çok büyük.")
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        raise ValueError("Geçerli bir zip dosyası değil.")
    summary = {"settings": 0, "applications": 0, "jobs": 0, "sections": {}}
    names = set(z.namelist())

    def read(n):
        info = z.getinfo(n)
        if info.file_size > MAX_IMPORT_BYTES:
            raise ValueError("Zip içeriği çok büyük.")
        return z.read(n)

    if "settings.json" in names:
        for k, v in json.loads(read("settings.json")).items():
            if not SENSITIVE.search(k):
                set_setting(k, v)
                summary["settings"] += 1
    if "applications.json" in names:
        recs = json.loads(read("applications.json"))
        for r in recs:
            if not r.get("source_ref"):
                r["source_ref"] = apps._ref("zip", r.get("company", ""), r.get("position", ""), r.get("applied_at", ""))
        summary["applications"] = apps.insert_records(recs)
    if "jobs.json" in names:
        summary["jobs"] = _import_jobs(json.loads(read("jobs.json")))
    for name, (_exp, imp) in _sections.items():
        prefix = f"{name}/"
        files = {n[len(prefix):]: read(n) for n in names
                 if n.startswith(prefix) and not n.endswith("/") and ".." not in n}
        if files:
            summary["sections"][name] = imp(files)
    return summary
