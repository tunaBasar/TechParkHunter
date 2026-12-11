"""Daha önce gönderilmiş başvuru maillerinin kaydı (data/outbox).

Tekrar gönderimi önlemek için tek ölçüt şirketin `application_status` alanı
olmamalı: bir yeniden scrape, elle yapılan bir düzeltme ya da silinip tekrar
eklenen bir şirket bu alanı `not_applied`'a döndürebilir. Bu yüzden
send_batch'in yazdığı outbox_*.json dosyalarındaki `sent_at` kayıtları da
"bu adrese zaten yazıldı" kanıtı olarak kullanılır.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

UI_SENT_LOG = "outbox_ui_sent.json"


def load_sent_history(outbox_dir: Path) -> tuple[set[str], set[str]]:
    """Gönderilmiş (sent_at dolu) kayıtların (e-posta adresleri, şirket id'leri)."""
    emails: set[str] = set()
    ids: set[str] = set()
    outbox_dir = Path(outbox_dir)
    if not outbox_dir.exists():
        return emails, ids
    for path in sorted(outbox_dir.glob("outbox_*.json")):
        try:
            items = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or not item.get("sent_at"):
                continue
            if item.get("to"):
                emails.add(str(item["to"]).strip().lower())
            if item.get("id"):
                ids.add(str(item["id"]))
    return emails, ids


def load_address_file(path: Path) -> set[str]:
    """bounced.txt / hold.txt gibi dosyalardan adresleri okur ("adres  # not")."""
    path = Path(path)
    if not path.exists():
        return set()
    out = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        address = line.split("#", 1)[0].strip().lower()
        if address:
            out.add(address)
    return out


def blocked_reason(outbox_dir: Path, company_id: str, email: str) -> str | None:
    """Bu şirkete/adrese mail gönderilmemesi gerekiyorsa nedenini döner."""
    email = (email or "").strip().lower()
    outbox_dir = Path(outbox_dir)
    sent_emails, sent_ids = load_sent_history(outbox_dir)
    if email in sent_emails:
        return f"{email} adresine daha önce mail gönderilmiş (outbox kaydı)."
    if company_id in sent_ids:
        return "Bu şirkete daha önce mail gönderilmiş (outbox kaydı)."
    if email in load_address_file(outbox_dir / "bounced.txt"):
        return f"{email} adresine giden mail daha önce geri döndü (bounced.txt)."
    if email in load_address_file(outbox_dir / "hold.txt"):
        return f"{email} elle bekletiliyor (hold.txt)."
    return None


def record_sent(outbox_dir: Path, item: dict) -> None:
    """Arayüzden gönderilen bir maili outbox geçmişine ekler."""
    outbox_dir = Path(outbox_dir)
    outbox_dir.mkdir(parents=True, exist_ok=True)
    path = outbox_dir / UI_SENT_LOG
    try:
        items = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    except ValueError:
        items = []
    items.append({**item, "sent_at": item.get("sent_at") or datetime.now(timezone.utc).isoformat()})
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def record_bounce(outbox_dir: Path, address: str, note: str = "") -> bool:
    """Geri dönen adresi bounced.txt'e ekler (zaten varsa eklemez). Kampanya ve send_batch bu
    adresi bir daha önermez. Eklendiyse True."""
    address = (address or "").strip().lower()
    if not address:
        return False
    outbox_dir = Path(outbox_dir)
    path = outbox_dir / "bounced.txt"
    if address in load_address_file(path):
        return False
    outbox_dir.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{address}  # {note}\n" if note else f"{address}\n")
    return True
