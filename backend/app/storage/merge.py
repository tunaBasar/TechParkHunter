"""Yeniden scrape edilen şirket verisini mevcut kayıtlarla birleştirme kuralları.

Scrape edilen veri sadece "kaynak" bilgisidir (isim, sektör, açıklama...).
Kullanıcının elle ya da betiklerle eklediği takip bilgisi (başvuru durumu,
notlar, bulunan web sitesi / e-posta) yeni bir taramayla ASLA silinmemelidir;
aksi halde daha önce başvurulmuş şirketler tekrar `not_applied` görünür ve
aynı adrese ikinci kez mail gidebilir.
"""

from app.storage.models import ApplicationStatus, Company

# Her zaman mevcut kayıttan korunan alanlar (scrape bunları hiç bilmez).
USER_FIELDS = ("application_status", "notes")

# Mevcut kayıtta dolu bir değer varsa o kalır (betiklerle bulunmuş olabilir);
# yoksa scrape'ten gelen değer kullanılır.
KEEP_EXISTING_FIELDS = ("website", "contact_email")

# Scrape'ten gelen değer doluysa o kullanılır (site güncellenmiş olabilir);
# boşsa mevcut değer korunur.
PREFER_FRESH_FIELDS = (
    "sector",
    "description",
    "full_description",
    "detail_url",
    "logo_url",
    "source_name",
)


def _is_empty(value) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        # Bazı kaynaklarda boş web sitesi "#" olarak kaydedilmiş.
        return value.strip() in ("", "#")
    if isinstance(value, (list, tuple, set, dict)):
        return len(value) == 0
    return False


def merge_company(existing: Company, fresh: Company) -> Company:
    """Aynı id'li iki kaydı birleştirir: `fresh` yeni scrape, `existing` eski kayıt."""
    updates: dict = {}

    for field in USER_FIELDS:
        updates[field] = getattr(existing, field)

    for field in KEEP_EXISTING_FIELDS:
        old = getattr(existing, field)
        updates[field] = old if not _is_empty(old) else getattr(fresh, field)

    for field in PREFER_FRESH_FIELDS:
        new = getattr(fresh, field)
        updates[field] = new if not _is_empty(new) else getattr(existing, field)

    # DB tarafıyla (UPSERT_COMPANY_SQL) aynı kural: yeni etiketler boş değilse
    # onlar, boşsa eskiler.
    updates["sector_tags"] = fresh.sector_tags or existing.sector_tags
    return fresh.model_copy(update=updates)


def _merge_duplicate(first: Company, other: Company) -> Company:
    """Aynı scrape içinde aynı id ile iki kez gelen kaydı tek kayda indirir.

    İlk kayıttaki dolu alanlar korunur, boş alanlar ikinciden doldurulur.
    Başvuru durumu iki kopyada farklıysa "en ileri" durum kazanır
    (örn. biri applied, biri not_applied ise applied).
    """
    updates: dict = {}
    for field in Company.model_fields:
        if field in ("id", "application_status", "notes", "sector_tags"):
            continue
        if _is_empty(getattr(first, field)) and not _is_empty(getattr(other, field)):
            updates[field] = getattr(other, field)

    if _status_rank(other.application_status) > _status_rank(first.application_status):
        updates["application_status"] = other.application_status

    notes = [n for n in (first.notes, other.notes) if n and n.strip()]
    updates["notes"] = " | ".join(dict.fromkeys(notes))
    updates["sector_tags"] = list(dict.fromkeys([*first.sector_tags, *other.sector_tags]))
    return first.model_copy(update=updates)


_STATUS_ORDER = [
    ApplicationStatus.NOT_APPLIED,
    ApplicationStatus.APPLIED,
    ApplicationStatus.REJECTED,
    ApplicationStatus.INTERVIEW,
    ApplicationStatus.ACCEPTED,
]


def _status_rank(status) -> int:
    try:
        return _STATUS_ORDER.index(ApplicationStatus(status))
    except ValueError:
        return 0


def dedupe_companies(companies: list[Company]) -> list[Company]:
    """Aynı id'ye sahip kayıtları (sırayı koruyarak) tek kayda indirir.

    id şirket adından üretildiği için aynı şirket listede iki kez geçerse aynı
    id oluşur. Tekrar eden kayıtlar JSON'da kalırsa güncellemeler sadece ilk
    kopyaya yazılır ve JSON ile veritabanı birbirinden kopar.
    """
    by_id: dict[str, Company] = {}
    for company in companies:
        if company.id in by_id:
            by_id[company.id] = _merge_duplicate(by_id[company.id], company)
        else:
            by_id[company.id] = company
    return list(by_id.values())


def merge_company_lists(
    existing: list[Company], fresh: list[Company]
) -> list[Company]:
    """Yeni scrape listesini mevcut listeyle birleştirir.

    - Yeni listede olan şirketler `merge_company` kurallarıyla güncellenir.
    - Yeni scrape'te çıkmayan (site değişmiş, sayfa hata vermiş vb.) eski
      şirketler silinmez; veritabanı da onları silmediği için JSON ile DB
      aynı kalır.
    """
    old_by_id = {c.id: c for c in dedupe_companies(existing)}
    merged: list[Company] = []
    for company in dedupe_companies(fresh):
        old = old_by_id.pop(company.id, None)
        merged.append(merge_company(old, company) if old else company)
    merged.extend(old_by_id.values())
    return merged
