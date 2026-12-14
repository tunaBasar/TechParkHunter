"""Başvuran bilgileri (form alanlarına girilecek yapılandırılmış iletişim verisi).

Gerçek değerler `DATA_DIR/profile/applicant.json` dosyasında durur (repoya girmez).
Şifre ve TC kimlik numarası bu yapıda bilerek yoktur.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.platform import db as platform_db

FIELDS: list[tuple[str, str]] = [
    ("first_name", "Ad"),
    ("middle_name", "İkinci ad"),
    ("last_name", "Soyad"),
    ("cv_display_name", "CV'de görünen ad (isteğe bağlı; boşsa ad + ikinci ad + soyad)"),
    ("email", "E-posta"),
    ("phone", "Telefon"),
    ("city", "Şehir"),
    ("district", "İlçe"),
    ("postal_code", "Posta kodu"),
    ("country", "Ülke"),
    ("work_permit_countries", "Çalışma izni olan diğer ülkeler (virgülle; ör. Almanya, AB)"),
    ("relocation_countries", "Taşınmaya açık olduğun ülkeler (virgülle; her yer de olur)"),
    ("address", "Adres"),
    ("linkedin", "LinkedIn"),
    ("github", "GitHub"),
    ("portfolio", "Portfolyo / web sitesi"),
    ("headline", "Unvan (ör. Yazılım Mühendisi)"),
    ("current_company", "Mevcut şirket"),
    ("university", "Üniversite"),
    ("degree", "Bölüm / derece"),
    ("graduation_year", "Mezuniyet yılı"),
    ("pronouns", "Hitap / zamir"),
]
KEYS = [k for k, _ in FIELDS]
FORBIDDEN = ("password", "sifre", "şifre", "parola", "tc", "tckn", "kimlik", "national_id")


def path() -> Path:
    return platform_db.default_data_dir() / "profile" / "applicant.json"


def get_applicant() -> dict:
    data: dict = {}
    p = path()
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8")) or {}
        except ValueError:
            data = {}
    return {k: str(data.get(k) or "") for k in KEYS}


def set_applicant(values: dict) -> dict:
    bad = [k for k in values if k.lower() == "tc" or any(f in k.lower() for f in FORBIDDEN if f != "tc")]
    if bad:
        raise ValueError("Şifre ve kimlik numarası saklanmaz.")
    cur = get_applicant()
    for k, v in values.items():
        if k in KEYS:
            cur[k] = str(v or "").strip()
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        p.chmod(0o600)
    except OSError:
        pass
    return cur


def full_name(a: dict) -> str:
    return " ".join(x for x in (a.get("first_name"), a.get("middle_name"), a.get("last_name")) if x)


def schema() -> list[dict]:
    return [{"key": k, "label": label} for k, label in FIELDS]


# --- İçe/dışa aktarma (sırsız; şifre/TC alanları hiç yok, içe aktarmada da reddedilir) ---

def export_section() -> dict[str, bytes]:
    return {"basvuran_bilgileri.json": json.dumps(get_applicant(), ensure_ascii=False, indent=2).encode()}


def import_section(files: dict[str, bytes]) -> int:
    data = files.get("basvuran_bilgileri.json")
    if data is None:
        return 0
    try:
        values = json.loads(data.decode("utf-8"))
    except ValueError:
        return 0
    if not isinstance(values, dict):
        return 0
    clean = {k: v for k, v in values.items() if k in KEYS}  # bilinmeyen/yasak anahtarlar atılır
    set_applicant(clean)
    return 1


def register_portability() -> None:
    from app.platform.portability import register_section

    register_section("basvuran_bilgileri", export_section, import_section)
