"""Başvuru geçmişi içe aktarma. Varsayılan dry-run; yazmak için --apply.

uv run python -m scripts.import_history --file X --format company_table|basvuru_kaydi|teknopark_db|outbox [--apply]
"""

import argparse

from app.platform.applications import insert_records, load_format


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", required=True)
    ap.add_argument("--format", required=True,
                    choices=["company_table", "basvuru_kaydi", "teknopark_db", "outbox"])
    ap.add_argument("--apply", action="store_true", help="Gerçekten yaz (varsayılan dry-run)")
    a = ap.parse_args()
    records = load_format(a.format, a.file)
    print(f"{len(records)} kayıt ayrıştırıldı.")
    for r in records[:10]:
        print(" -", r["company"], "|", r.get("position", ""), "|", r.get("status", ""))
    if a.apply:
        print(f"{insert_records(records)} yeni kayıt eklendi.")
    else:
        print("Dry-run: yazılmadı. --apply ile yaz.")


if __name__ == "__main__":
    main()
