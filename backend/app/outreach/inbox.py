"""Gelen kutusu takibi (Gmail IMAP, salt okunur): cevap / geri dönen mail / otomatik yanıt."""

from __future__ import annotations

import asyncio
import email
import imaplib
import logging
import re
import sqlite3
from datetime import date, timedelta
from email import policy
from email.utils import parseaddr
from pathlib import Path
from typing import Callable

from app.outreach import store

log = logging.getLogger(__name__)

BOUNCE_SENDER = re.compile(r"(mailer-daemon|postmaster|mail delivery subsystem)", re.I)
BOUNCE_SUBJECT = re.compile(r"(delivery status notification|undeliver|delivery has failed|returned mail|"
                            r"mail delivery failed|teslim edilemedi|gönderilemedi)", re.I)
AUTO_SUBJECT = re.compile(r"(out of office|automatic reply|auto[- ]?reply|autoreply|otomatik yanıt|"
                          r"ofis dışında|izinde|yanıt: otomatik)", re.I)
# Kişisel posta sağlayıcıları: alan adı eşleşmesi yalnız şirket alan adlarında yapılır.
FREE_MAIL = {"gmail.com", "googlemail.com", "hotmail.com", "outlook.com", "live.com", "yahoo.com",
             "yandex.com", "yandex.com.tr", "icloud.com", "me.com", "proton.me", "protonmail.com", "msn.com"}
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def company_domains(addresses: set[str]) -> dict[str, str]:
    """{alan adı: yazdığımız adres} (kişisel posta sağlayıcıları hariç)."""
    out: dict[str, str] = {}
    for a in sorted(addresses):
        dom = a.rsplit("@", 1)[-1]
        if "@" in a and dom not in FREE_MAIL:
            out.setdefault(dom, a)
    return out


def classify(msg, our_addresses: set[str], domains: dict[str, str] | None = None) -> dict:
    """{"kind": reply|bounce|auto_reply|other, "address", "subject", "message_id", "matched"}

    `matched`: yazdığımız adres. Cevap başka bir adresten gelse de (info@ yerine ik@) aynı şirket
    alan adındaysa o maile eşlenir."""
    sender = parseaddr(str(msg.get("From", "")))[1].lower()
    subject = str(msg.get("Subject", ""))
    info = {"kind": "other", "address": sender, "subject": subject,
            "message_id": str(msg.get("Message-ID", "")).strip() or f"{sender}|{subject}|{msg.get('Date', '')}"}
    ctype = msg.get_content_type()
    is_dsn = ctype == "multipart/report" or BOUNCE_SENDER.search(sender) or BOUNCE_SUBJECT.search(subject)
    if is_dsn:
        failed = _failed_recipient(msg, our_addresses)
        if failed or BOUNCE_SENDER.search(sender):
            info.update(kind="bounce", address=failed or "")
            return info
    auto = str(msg.get("Auto-Submitted", "no")).lower() != "no" or msg.get("X-Autoreply") \
        or str(msg.get("Precedence", "")).lower() in ("auto_reply", "bulk", "junk") or AUTO_SUBJECT.search(subject)
    dom = sender.rsplit("@", 1)[-1]
    if sender in our_addresses:
        info["kind"] = "auto_reply" if auto else "reply"
    elif domains and dom in domains:
        info.update(kind="auto_reply" if auto else "reply", matched=domains[dom])
    elif auto:
        info["kind"] = "auto_reply"
    return info


def body_snippet(msg, limit: int = 300) -> str:
    """Düz metin gövdenin ilk `limit` karakteri (asistan bağlamı için; e-postalar maskelenir)."""
    try:
        part = msg.get_body(preferencelist=("plain",)) if hasattr(msg, "get_body") else None
        text = part.get_content() if part is not None else ""
        if not text and not msg.is_multipart():
            payload = msg.get_payload(decode=True) or b""
            text = payload.decode(msg.get_content_charset() or "utf-8", "replace")
    except Exception:  # noqa: BLE001 - bozuk gövde özet dışı kalır
        return ""
    text = EMAIL_RE.sub("[e-posta]", " ".join(str(text).split()))
    return text[:limit]


def _failed_recipient(msg, ours: set[str]) -> str:
    cands: list[str] = []
    for h in ("X-Failed-Recipients",):
        if msg.get(h):
            cands += EMAIL_RE.findall(str(msg[h]))
    for part in msg.walk():
        if part.get_content_type() == "message/delivery-status":
            cands += [m.group(1) for m in re.finditer(r"Final-Recipient:\s*rfc822;\s*(\S+)", str(part), re.I)]
    if not cands:
        try:
            body = msg.get_body(preferencelist=("plain",))
            cands += EMAIL_RE.findall(body.get_content() if body else "")
        except Exception:
            pass
    cands = [c.lower().strip("<>") for c in cands]
    for c in cands:
        if c in ours:
            return c
    return cands[0] if cands else ""


def _our_addresses(outbox: Path) -> set[str]:
    from app.email.history import load_sent_history
    return store.sent_addresses() | load_sent_history(outbox)[0]


def fetch_messages(address: str, password: str, days: int = 14, max_messages: int = 300,
                   imap_factory: Callable[[str], "imaplib.IMAP4_SSL"] = imaplib.IMAP4_SSL) -> list:
    from app.alerts.reader import IMAP_HOST, AlertMailboxError
    if not address or not password:
        raise AlertMailboxError("Gmail adresi ve uygulama şifresi tanımlı değil.")
    # Yerel pencere kapanırken iş parçacığı sonsuza dek IMAP soketinde kalmasın.
    imap = imap_factory(IMAP_HOST, timeout=15) if imap_factory is imaplib.IMAP4_SSL else imap_factory(IMAP_HOST)
    try:
        imap.login(address, password)
        imap.select("INBOX", readonly=True)
        since = (date.today() - timedelta(days=days)).strftime("%d-%b-%Y")
        typ, data = imap.search(None, "SINCE", since)
        if typ != "OK":
            raise AlertMailboxError("Posta araması başarısız.")
        out = []
        for mid in sorted((data[0] or b"").split(), key=int)[-max_messages:]:
            typ, parts = imap.fetch(mid, "(BODY.PEEK[])")
            if typ == "OK" and parts and isinstance(parts[0], tuple):
                out.append(email.message_from_bytes(parts[0][1], policy=policy.default))
        return out
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def _note_company(address: str, text: str) -> None:
    from app.platform.db import default_db_path
    try:
        conn = sqlite3.connect(default_db_path())
        conn.execute("UPDATE companies SET notes = CASE WHEN COALESCE(notes,'')='' THEN ? ELSE notes || ' | ' || ? END "
                     "WHERE lower(contact_email)=?", (text, text, address))
        conn.commit()
        conn.close()
    except sqlite3.Error:
        pass


def _update_application(item_id: int, status: str) -> None:
    from app.platform.db import connect
    with connect() as c:
        c.execute("UPDATE applications SET status=? WHERE source_ref=?", (status, f"outreach:{item_id}"))


def process_messages(msgs: list, outbox: Path) -> dict:
    """Mesajları sınıflandırır, kuyruk/geçmiş/şirket durumunu günceller. Özet döner."""
    from app.platform.db import connect
    store.init()
    ours = _our_addresses(outbox)
    domains = company_domains(ours)
    counts = {"reply": 0, "bounce": 0, "auto_reply": 0, "other": 0, "new_replies": []}
    for msg in msgs:
        info = classify(msg, ours, domains)
        with connect() as c:
            if c.execute("SELECT 1 FROM outreach_inbox WHERE message_id=?", (info["message_id"],)).fetchone():
                continue
        kind = info["kind"]
        addr = info.get("matched") or info["address"]
        item = next((i for i in store.list_items("email") if i["to_addr"].lower() == addr and i["status"] in
                     ("sent", "replied", "bounced")), None) if addr else None
        stamp = store.now_iso()
        if kind == "reply":
            if item:
                store.update(item["id"], {"status": "replied", "reply_at": stamp})
                _update_application(item["id"], "Cevap geldi")
            _note_company(addr, f"[{store.today()}] Cevap geldi")
            counts["new_replies"].append({"address": addr, "subject": info["subject"],
                                          "company": item["company"] if item else ""})
        elif kind == "bounce" and addr:
            if item:
                store.update(item["id"], {"status": "bounced", "error": "Mail geri döndü (teslim edilemedi)."})
                _update_application(item["id"], "Mail geri döndü")
            _note_company(addr, f"[{store.today()}] Mail geri döndü")
            from app.email.history import record_bounce
            record_bounce(outbox, addr, f"gelen kutusu {store.today()}")
        counts[kind] += 1
        with connect() as c:
            c.execute("INSERT OR IGNORE INTO outreach_inbox (message_id, kind, address, item_id, subject, "
                      "received_at, processed_at, snippet) VALUES (?,?,?,?,?,?,?,?)",
                      (info["message_id"], kind, addr, item["id"] if item else None, info["subject"][:200],
                       str(msg.get("Date", "")), stamp, body_snippet(msg) if kind == "reply" else ""))
    return counts


async def check_inbox(*, imap_factory=imaplib.IMAP4_SSL, outbox: Path | None = None, credentials=None,
                      push=None) -> dict:
    from app.alerts.reader import gmail_credentials
    from app.config import settings

    outbox = outbox or Path(settings.DATA_DIR) / "outbox"
    addr, pwd = credentials or gmail_credentials()
    status = {"checked_at": store.now_iso(), "ok": False, "error": ""}
    try:
        msgs = await asyncio.to_thread(fetch_messages, addr, pwd, 14, 300, imap_factory)
        counts = process_messages(msgs, outbox)
        status.update(ok=True, replies=counts["reply"], bounces=counts["bounce"], auto_replies=counts["auto_reply"])
        if push is None:
            from app.platform.notifications import send_push as push
        for r in counts["new_replies"]:
            who = r["company"] or r["address"]
            push("Cevap geldi", f"{who}: {r['subject']}"[:140], "/basvurular")
    except Exception as exc:
        log.warning("Gelen kutusu okunamadı: %s", type(exc).__name__)
        status["error"] = "Gelen kutusu okunamadı: " + (str(exc) if "şifre" in str(exc) else type(exc).__name__)
    store.set_state("inbox_status", status)
    return status


def inbox_status() -> dict:
    from app.alerts.reader import gmail_credentials
    addr, pwd = gmail_credentials()
    return {"configured": bool(addr and pwd), **(store.get_state("inbox_status") or {"ok": None, "checked_at": ""})}
