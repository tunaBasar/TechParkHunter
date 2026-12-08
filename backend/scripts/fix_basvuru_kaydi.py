"""Eski içe aktarmada kanal sütununa düşen ATS puanını düzeltir (source_ref ile eşleşir).

uv run python -m scripts.fix_basvuru_kaydi --file basvuru_kaydi.md [--apply]
Varsayılan dry-run. İdempotent: zaten doğru olan satırlara dokunmaz.
"""

import argparse

from app.platform.applications import init, parse_basvuru_kaydi
from app.platform.db import connect


def fix(records: list[dict], apply: bool = False, db_path: str | None = None) -> list[dict]:
    init(db_path)
    changes = []
    with connect(db_path) as c:
        for r in records:
            row = c.execute("SELECT id, channel, notes FROM applications WHERE source_ref=?",
                            (r["source_ref"],)).fetchone()
            if not row:
                continue
            new_notes = row["notes"] or r.get("notes", "")
            if row["channel"] == r["channel"] and new_notes == (row["notes"] or ""):
                continue
            changes.append({"id": row["id"], "company": r["company"], "old": row["channel"], "new": r["channel"]})
            if apply:
                c.execute("UPDATE applications SET channel=?, notes=? WHERE id=?",
                          (r["channel"], new_notes, row["id"]))
    return changes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--apply", action="store_true", help="Gerçekten yaz (varsayılan dry-run)")
    a = ap.parse_args()
    with open(a.file, encoding="utf-8") as f:
        records = parse_basvuru_kaydi(f.read())
    changes = fix(records, a.apply)
    for ch in changes:
        print(f" - {ch['company']}: '{ch['old']}' -> '{ch['new']}'")
    print(f"{len(changes)} satır {'düzeltildi' if a.apply else 'düzeltilecek (dry-run, yazılmadı; --apply ile yaz)'}.")


if __name__ == "__main__":
    main()
