"""CV ekli, kişiye özel başvuru e-postalarını iki adımda gönderir.

1) HAZIRLA (hiçbir şey göndermez):
    uv run python -m scripts.send_batch prepare
    → data/outbox/outbox_<tarih>.json  (gönderilecek liste)
    → data/outbox/outbox_<tarih>.md    (okunabilir önizleme)
   Önizlemeyi oku; göndermek istemediğin şirketlerin JSON'daki "skip" alanını
   true yap.

2) GÖNDER (sadece onayladığın dosyadakiler gider):
    uv run python -m scripts.send_batch send --outbox data/outbox/outbox_<tarih>.json --limit 25

Güvenlik kuralları:
- Sadece application_status = not_applied olan şirketler seçilir; gönderim
  anında da tekrar kontrol edilir.
- Daha önce yazılmış bir e-posta adresine (Ağustos turu dahil) tekrar yazılmaz.
- İstanbul teknoparkları (itu_ari, teknopark_istanbul) hariçtir.
- Her gönderim arasında 60–120 sn beklenir; --limit ile tur başına üst sınır.
- Gönderilen her şirket "applied" olarak işaretlenir ve outbox dosyasına
  sent_at yazılır; yarıda kalırsa aynı komut kaldığı yerden devam eder.
"""

import argparse
import asyncio
import json
import random
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

import aiosmtplib

from app.ai.email_template_v2 import build_email
from app.email.checks import address_warnings
from app.email.history import load_sent_history
from scripts.relevance import classify
from app.config import settings
from scripts.common import (
    EXCLUDED_SOURCES,
    OUTBOX_DIR,
    contacted_emails,
    db_connect,
    is_software_company,
    load_companies,
    to_company,
    update_company,
)

DEFAULT_CV = Path(settings.CV_PATH).expanduser()
ATTACHMENT_NAME = settings.CV_ATTACHMENT_NAME
NOTE = "TechParkHunter Kasım 2026 turu (CV ekli)"
# Öncelik sırası: önce Isparta, sonra İzmir teknoparkları, sonra diğerleri.
PRIORITY = ["gbteknokent_isparta", "depark", "teknopark_izmir", "ege_teknopark"]


def prepare(args: argparse.Namespace) -> None:
    conn = db_connect()
    companies = load_companies(conn)
    already = contacted_emails(companies)
    bounced_file = OUTBOX_DIR / "bounced.txt"
    bounced = set(bounced_file.read_text().split()) if bounced_file.exists() else set()
    # Elle bekletilen adresler: her satır "adres  # neden". Gönderilmez, prepare'de sayılır.
    hold_file = OUTBOX_DIR / "hold.txt"
    held = {ln.split("#")[0].strip().lower() for ln in hold_file.read_text().splitlines()
            if ln.split("#")[0].strip()} if hold_file.exists() else set()
    # Önceki turlarda gerçekten gönderilmiş adresler/şirketler. Durum alanı
    # bir şekilde not_applied'a dönmüş olsa bile (örn. yeniden scrape) bunlara
    # tekrar yazılmaz.
    sent_emails, sent_ids = load_sent_history(OUTBOX_DIR)

    candidates = [c for c in companies if c.get("application_status") == "not_applied"
                  and c.get("contact_email") and c.get("source") not in EXCLUDED_SOURCES]
    rel = {} if args.all_sectors else classify(candidates)

    irrelevant: list[tuple[dict, str]] = []
    seen: set[str] = set()
    items, skipped = [], {"istanbul": 0, "ilgisiz sektör": 0, "e-posta daha önce yazılmış": 0, "tekrar": 0}
    for c in companies:
        email = (c.get("contact_email") or "").strip().lower()
        if c.get("application_status") != "not_applied" or not email:
            continue
        if c.get("source") in EXCLUDED_SOURCES:
            skipped["istanbul"] += 1
            continue
        if args.sources and c.get("source") not in args.sources:
            continue
        if not args.all_sectors and not rel.get(c["id"], {}).get("relevant"):
            skipped["ilgisiz sektör"] += 1
            irrelevant.append((c, rel.get(c["id"], {}).get("why", "")))
            continue
        if email.lower() in held:
            skipped["elle bekletildi (hold.txt)"] = skipped.get("elle bekletildi (hold.txt)", 0) + 1
            continue
        if email in bounced:
            skipped["e-posta daha önce geri döndü"] = skipped.get("e-posta daha önce geri döndü", 0) + 1
            continue
        if email in already:
            skipped["e-posta daha önce yazılmış"] += 1
            continue
        if email in sent_emails or c["id"] in sent_ids:
            skipped["outbox geçmişinde gönderilmiş"] = skipped.get("outbox geçmişinde gönderilmiş", 0) + 1
            continue
        if email in seen:
            skipped["tekrar"] += 1
            continue
        seen.add(email)
        subject, body = build_email(to_company(c))
        # Güvenlik: e-posta alan adı firmanın sitesiyle ya da adıyla eşleşmiyorsa
        # ya da satış/destek adresiyse otomatik gönderme; önizlemede "kontrol et"
        # olarak işaretle (kurallar: app/email/checks.py).
        warnings = address_warnings(email, c["name"], c.get("website"))
        items.append({
            "id": c["id"], "source": c["source"], "name": c["name"], "to": email,
            "website": c.get("website"), "subject": subject, "body": body,
            "skip": bool(warnings),
            "check": warnings[0] if warnings else "",
            "why": rel.get(c["id"], {}).get("why", ""),
            "sent_at": None,
        })

    items.sort(key=lambda it: PRIORITY.index(it["source"]) if it["source"] in PRIORITY else len(PRIORITY))

    OUTBOX_DIR.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d_%H%M}"
    jpath = OUTBOX_DIR / f"outbox_{stamp}.json"
    mpath = OUTBOX_DIR / f"outbox_{stamp}.md"
    jpath.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

    ok_items = [it for it in items if not it["skip"]]
    chk_items = [it for it in items if it["skip"]]
    lines = [f"# Gönderim önizlemesi — {len(ok_items)} gönderilecek, {len(chk_items)} kontrol bekliyor", "",
             "Elenenler: " + ", ".join(f"{k}: {v}" for k, v in skipped.items()), "",
             "## Gönderilecekler", "", "| # | Teknopark | Şirket | Site | E-posta | Neden ilgili |", "|---|---|---|---|---|---|"]
    for i, it in enumerate(ok_items, 1):
        lines.append(f"| {i} | {it['source']} | {it['name']} | {it.get('website') or '-'} | {it['to']} | {it.get('why','')} |")
    lines += ["", "## Kontrol bekleyenler (skip=true; doğruysa JSON'da false yap)", "",
              "| # | Teknopark | Şirket | Site | E-posta |", "|---|---|---|---|---|"]
    for i, it in enumerate(chk_items, 1):
        lines.append(f"| {i} | {it['source']} | {it['name']} | {it.get('website') or '-'} | {it['to']} |")
    lines += ["", f"## İlgisiz bulunup elenenler ({len(irrelevant)})", "",
              "Yanlış elendiğini düşündüğün varsa söyle; listeye geri ekleriz.", "",
              "| Teknopark | Şirket | Site | Gerekçe |", "|---|---|---|---|"]
    for c, why in irrelevant:
        lines.append(f"| {c['source']} | {c['name']} | {c.get('website') or '-'} | {why} |")
    for it in ok_items[:3]:
        lines += ["", "---", f"**Kime:** {it['to']}  ", f"**Konu:** {it['subject']}  ",
                  f"**Ek:** {ATTACHMENT_NAME}", "", "```", it["body"], "```"]
    mpath.write_text("\n".join(lines), encoding="utf-8")

    print(f"📝 {len(ok_items)} e-posta hazır, {len(chk_items)} tanesi kontrol bekliyor (hiçbiri gönderilmedi).")
    print(f"   Elenenler: {skipped}")
    print(f"   Liste:     {jpath}")
    print(f"   Önizleme:  {mpath}")


async def send(args: argparse.Namespace) -> None:
    if not (settings.GMAIL_ADDRESS and settings.GMAIL_APP_PASSWORD):
        raise SystemExit("❌ .env içinde GMAIL_ADDRESS ve GMAIL_APP_PASSWORD gerekli.")
    cv = Path(args.cv).expanduser()
    if not cv.exists():
        raise SystemExit(f"❌ CV bulunamadı: {cv}")
    cv_bytes = cv.read_bytes()

    opath = Path(args.outbox)
    items = json.loads(opath.read_text(encoding="utf-8"))
    pending = [it for it in items if not it.get("skip") and not it.get("sent_at")]
    batch = pending[: args.limit] if args.limit else pending
    print(f"📤 {len(batch)} e-posta gönderilecek (kalan bekleyen: {len(pending)}).")

    conn = db_connect()
    by_id = {c["id"]: c for c in load_companies(conn)}
    sent_emails, sent_ids = load_sent_history(OUTBOX_DIR)

    for i, it in enumerate(batch, 1):
        c = by_id.get(it["id"])
        if not c or c.get("application_status") != "not_applied":
            print(f"  ↷ {it['name'][:50]}: artık not_applied değil, atlandı.")
            it["skip"] = True
            continue
        if it["to"].strip().lower() in sent_emails or it["id"] in sent_ids:
            print(f"  ↷ {it['name'][:50]} <{it['to']}>: başka bir outbox'ta zaten gönderilmiş, atlandı.")
            it["skip"] = True
            it["check"] = "daha önce gönderilmiş (outbox geçmişi)"
            continue

        msg = EmailMessage()
        msg["From"] = f"H. Tunahan Başar <{settings.GMAIL_ADDRESS}>"
        msg["To"] = it["to"]
        msg["Subject"] = it["subject"]
        msg.set_content(it["body"])
        msg.add_attachment(cv_bytes, maintype="application", subtype="pdf",
                           filename=ATTACHMENT_NAME)
        try:
            await aiosmtplib.send(
                msg, hostname="smtp.gmail.com", port=587, start_tls=True,
                username=settings.GMAIL_ADDRESS, password=settings.GMAIL_APP_PASSWORD,
                timeout=30,
            )
        except aiosmtplib.SMTPException as exc:
            print(f"  ✗ {it['name'][:50]} <{it['to']}>: {exc}")
            if isinstance(exc, aiosmtplib.SMTPAuthenticationError):
                break
            continue

        it["sent_at"] = datetime.now(timezone.utc).isoformat()
        opath.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        sent_emails.add(it["to"].strip().lower())
        sent_ids.add(it["id"])
        # Mevcut notu silme, sonuna ekle.
        notes = " | ".join(n for n in ((c.get("notes") or "").strip(), NOTE) if n)
        update_company(conn, c, {"application_status": "applied", "notes": notes})
        print(f"  ✓ [{i}/{len(batch)}] {it['name'][:50]} <{it['to']}>")

        if i < len(batch):
            await asyncio.sleep(random.uniform(60, 120))

    opath.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    left = sum(1 for it in items if not it.get("skip") and not it.get("sent_at"))
    print(f"✅ Tur bitti. Bekleyen: {left}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--sources", nargs="*")
    p.add_argument("--all-sectors", action="store_true")
    s = sub.add_parser("send")
    s.add_argument("--outbox", required=True)
    s.add_argument("--limit", type=int, default=25)
    s.add_argument("--cv", default=str(DEFAULT_CV))
    args = ap.parse_args()
    if args.cmd == "prepare":
        prepare(args)
    else:
        asyncio.run(send(args))


if __name__ == "__main__":
    main()
