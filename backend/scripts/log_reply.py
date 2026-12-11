"""Gönderilen bir başvuruya gelen cevabı ya da geri dönen maili kaydeder.

    uv run python -m scripts.log_reply letstalk@testinium.com --bounce "550 5.4.1 access denied"
    uv run python -m scripts.log_reply kurumsal@teknokar.com "Başvuru alındı, uygun pozisyon olursa dönecekler"

--bounce: adres data/outbox/bounced.txt'e eklenir; prepare bu adresi bir daha
kullanmaz. Firma "applied" kalır (yeniden aynı adrese gitmesin diye), notuna
"MAIL GERİ DÖNDÜ" yazılır. Normal cevapta sadece not eklenir.
"""

import argparse
import json
from datetime import datetime

from app.email.history import record_bounce
from scripts.common import OUTBOX_DIR, db_connect, load_companies, update_company


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("email")
    ap.add_argument("note", nargs="?", default="")
    ap.add_argument("--bounce", metavar="HATA")
    args = ap.parse_args()
    email = args.email.strip().lower()

    ids = set()
    for f in OUTBOX_DIR.glob("outbox_*.json"):
        try:
            for it in json.loads(f.read_text(encoding="utf-8")):
                if it.get("to", "").lower() == email and it.get("sent_at"):
                    ids.add(it["id"])
        except (ValueError, TypeError):
            continue

    conn = db_connect()
    companies = {c["id"]: c for c in load_companies(conn)}
    ids |= {cid for cid, c in companies.items() if (c.get("contact_email") or "").lower() == email}
    if not ids:
        raise SystemExit(f"❌ {email} adresine gönderilmiş bir başvuru bulunamadı.")

    today = f"{datetime.now():%d.%m.%Y}"
    text = f"[{today}] MAIL GERİ DÖNDÜ: {args.bounce}" if args.bounce else f"[{today}] CEVAP: {args.note}"
    if args.bounce:
        record_bounce(OUTBOX_DIR, email)  # uygulamanın gelen kutusu da aynı kaydı kullanır
    for cid in ids:
        c = companies[cid]
        notes = ((c.get("notes") or "") + " | " + text).strip(" |")
        update_company(conn, c, {"notes": notes, "contact_email": email})
        print(f"✓ {c['name']}: {text}")


if __name__ == "__main__":
    main()
