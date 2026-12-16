"""Gmail'den (IMAP, salt okunur) iş alarmı maillerini okur."""

from __future__ import annotations

import email
import imaplib
from datetime import date, timedelta
from email import policy
from typing import Callable

from app.alerts.parser import AlertLink, analyze
from app.config import settings

IMAP_HOST = "imap.gmail.com"
ALERT_SENDERS = ("linkedin.com", "indeed.com", "kariyer.net", "youthall.com")


def gmail_credentials(secret_store=None) -> tuple[str, str]:
    """Önce SecretStore (gmail_address / gmail_app_password), yoksa Settings."""
    addr = pwd = ""
    try:
        if secret_store is None:
            from app.platform.secrets import get_secret_store
            secret_store = get_secret_store()
        addr = secret_store.get("gmail_address") or ""
        pwd = secret_store.get("gmail_app_password") or ""
    except Exception:
        pass
    from app.platform.tenancy import current_user_id

    if current_user_id() != 1:  # .env Gmail bilgisi yalnız taşınan ilk hesabındır
        return (addr, pwd)
    return (addr or settings.GMAIL_ADDRESS, pwd or settings.GMAIL_APP_PASSWORD)


class AlertMailboxError(RuntimeError):
    pass


def read_alert_links(address: str, password: str, days: int = 7, max_messages: int = 60,
                     imap_factory: Callable[[str], "imaplib.IMAP4_SSL"] = imaplib.IMAP4_SSL,
                     unparsed: list | None = None,
                     stats: dict | None = None, confirmations: list | None = None) -> list[AlertLink]:
    """Son `days` günün alarm maillerinden ilan bağlantıları. Posta kutusunu değiştirmez
    (salt okunur seçim + BODY.PEEK; okundu işareti konmaz). `unparsed` verilirse tanınan
    gönderenden gelip ilan içerdiği anlaşılan ama kalıba uymayan iletiler oraya eklenir (yapay zeka ile okunabilsin)."""
    if not address or not password:
        raise AlertMailboxError("Gmail adresi ve uygulama şifresi tanımlı değil.")
    # Yerel uygulama kapanışında soket beklemesi sınırlı kalsın.
    imap = imap_factory(IMAP_HOST, timeout=15) if imap_factory is imaplib.IMAP4_SSL else imap_factory(IMAP_HOST)
    try:
        imap.login(address, password)
        imap.select("INBOX", readonly=True)
        since = (date.today() - timedelta(days=days)).strftime("%d-%b-%Y")
        found: set[bytes] = set()
        for sender in ALERT_SENDERS:
            typ, data = imap.search(None, "FROM", sender, "SINCE", since)
            if typ != "OK":
                raise AlertMailboxError("Posta araması başarısız.")
            found.update((data[0] or b"").split())
        ids = sorted(found, key=int)[-max_messages:]
        links: dict[tuple[str, str], AlertLink] = {}
        for mid in ids:
            typ, parts = imap.fetch(mid, "(BODY.PEEK[])")
            if typ != "OK" or not parts or not isinstance(parts[0], tuple):
                continue
            msg = email.message_from_bytes(parts[0][1], policy=policy.default)
            res = analyze(msg)
            found_links = res.links
            if stats is not None:
                stats[res.kind] = stats.get(res.kind, 0) + 1
            if res.kind == "apply_confirmation" and confirmations is not None:
                confirmations.append(msg)  # ileride başvuru geçmişine bağlanır
            if res.kind == "unrecognized" and unparsed is not None:
                unparsed.append(msg)  # yalnızca ilan içerdiği anlaşılanlar yapay zekaya gider
            for link in found_links:
                links.setdefault((link.site, link.external_id), link)
        return list(links.values())
    finally:
        try:
            imap.logout()
        except Exception:
            pass
