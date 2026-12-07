"""Kişiye özel başvuru e-postası şablonu (v2, Kasım 2026).

LLM çağrısı yapmaz. Şirket adı, teknopark ve şehir bilgisini sabit, doğrulanmış
bir özgeçmiş özetiyle birleştirir. Metindeki her iddia CV.pdf ile birebir
uyumludur; şablonu değiştirirken CV'de olmayan bir şey eklemeyin.
"""

import re
import unicodedata

from app.storage.models import Company

SENDER_NAME = "H. Tunahan Başar"
SENDER_PHONE = "+90 541 458 11 31"
SENDER_EMAIL = "basartuna35@gmail.com"
LINKEDIN = "linkedin.com/in/tuna-başar"
GITHUB = "github.com/tunaBasar"
PORTFOLIO = "tunabasar.netlify.app"

# Yerinde yalnızca İzmir ve Isparta; diğer şehirler için sadece uzaktan.
REMOTE_LINE = "Uzaktan çalışmaya uygunum; yerinde ya da hibrit çalışmayı ise İzmir ve Isparta'da değerlendiriyorum."

# Savunma/havacılık firmaları için Ankara'da yerinde çalışmaya açığım.
ANKARA_ONSITE_LINE = "Ankara'da yerinde çalışmaya açığım; uzaktan çalışmaya da uygunum."
_DEFENSE_WORDS = ("SAVUNMA", "HAVACILIK", "DEFENCE", "DEFENSE", "AERO", "UZAY",
                  # Adında savunma geçmeyen ama savunma yazılımı yapan bilinen firmalar
                  "AYDIN YAZILIM VE ELEKTRONIK",  # AYESAŞ (ASELSAN iştiraki)
                  "MILSOFT", "ICTERRA", "ESEN SISTEM",
                  "ANOVA ARGE")  # Ege Teknopark profili: "başta savunma sanayii olmak üzere"

# Kaynak (teknopark slug) -> (teknoparkın okunur adı, şehir cümlesi)
SOURCE_INFO: dict[str, tuple[str, str]] = {
    "depark": ("DEPARK (Dokuz Eylül Teknopark)", "İzmir'de yaşıyorum; yerinde, hibrit ya da uzaktan çalışabilirim."),
    "teknopark_izmir": ("Teknopark İzmir (İYTE)", "İzmir'de yaşıyorum; yerinde, hibrit ya da uzaktan çalışabilirim."),
    "ege_teknopark": ("Ege Teknopark", "İzmir'de yaşıyorum; yerinde, hibrit ya da uzaktan çalışabilirim."),
    "teknopark_ankara": ("Teknopark Ankara", REMOTE_LINE),
    "bilkent_cyberpark": ("Bilkent Cyberpark", REMOTE_LINE),
    "odtu_teknokent": ("ODTÜ Teknokent", REMOTE_LINE),
    "kou_teknopark": ("Kocaeli Üniversitesi Teknopark", REMOTE_LINE),
    "gosb_teknopark": ("GOSB Teknopark", REMOTE_LINE),
    "gbteknokent_isparta": ("Göller Bölgesi Teknokent", "Isparta'da okuyorum; yerinde, hibrit ya da uzaktan çalışabilirim."),
    "antalya_teknokent": ("Antalya Teknokent", REMOTE_LINE),
    "antalya_osb_teknopark": ("Antalya OSB Teknopark", REMOTE_LINE),
    "bursa_teknopark": ("Bursa Teknopark", REMOTE_LINE),
    "canakkale_teknopark": ("Çanakkale Teknopark", REMOTE_LINE),
}
DEFAULT_CITY_LINE = REMOTE_LINE

# Şirket adındaki yasal/genel ekler: kısa adı bulmak için ilk bu kelimelerden
# birine gelince durulur.
_GENERIC_WORDS = {
    "YAZILIM", "YAZILIMI", "BİLİŞİM", "BILISIM", "TEKNOLOJİ", "TEKNOLOJİLERİ", "TEKNOLOJILERI",
    "TEKNOLOJİK", "BİLGİSAYAR", "BİLGİ", "SANAYİ", "SANAYI", "SAN.", "SAN", "TİCARET", "TIC.",
    "TİC.", "TİC", "VE", "A.Ş.", "A.Ş", "AŞ", "A.S.", "ANONİM", "LİMİTED", "LTD.", "LTD",
    "ŞTİ.", "ŞTİ", "ŞİRKETİ", "AR-GE", "ARGE", "DANIŞMANLIK", "MÜHENDİSLİK", "ELEKTRONİK",
    "SİSTEMLERİ", "SİSTEMLER", "HİZMETLERİ", "LIMITED", "INC.", "INC", "LLC", "TECHNOLOGY",
    "TECHNOLOGIES", "SOFTWARE", "ENERJİ", "SAVUNMA", "MEDİKAL", "İLETİŞİM", "ÜRETİM", "İTHALAT",
    "İHRACAT", "DIŞ", "İÇ", "DİJİTAL", "AKILLI", "INFORMATION", "SYSTEMS", "SOLUTIONS",
}

# Büyük harfli firma adlarında "I" çoğunlukla marka adının "i"sidir (NAUTILICA → Nautilica).
_GENERIC_FOLDED: set[str] = set()

_TR_LOWER = str.maketrans({"I": "i", "İ": "i"})


def _fold(word: str) -> str:
    """Karşılaştırma için: Türkçe karakterleri ASCII'ye indirip büyük harf yapar."""
    w = word.replace("ı", "i").replace("İ", "I").strip(",.")
    w = unicodedata.normalize("NFKD", w).encode("ascii", "ignore").decode()
    return w.upper()


_GENERIC_FOLDED.update(_fold(g) for g in _GENERIC_WORDS)
_GENERIC_FOLDED.update({"ARASTIRMA", "GELISTIRME", "TASARIM", "PAZARLAMA", "PROJE",
                        "HIZMETLER", "COZUMLERI", "COZUMLER", "TIBBI", "URUNLER", "OYUN",
                        "YAZILIMLARI", "ULUSLARARASI", "KOLL", "KOLL.", "CEVRE", "BUSINESS",
                        "SAGLIK", "DANISMANLIGI", "YAPAY", "IMZA", "ELEKTRIK", "FINANS",
                        "FINANSAL", "ILERI", "TEKNOLOJILER", "UYKU", "ZEKA", "SISTEM"})


def _tr_title(word: str) -> str:
    if not word:
        return word
    if any(ch.isdigit() for ch in word) or (len(word) <= 3 and word.isupper()):
        return word  # "4S", "ABC" gibi kısaltmaları olduğu gibi bırak
    lower = word.translate(_TR_LOWER).lower()
    first = lower[0]
    if word[0] == "I":
        first = "I"  # INNOSA -> Innosa (İngilizce marka adları)
    else:
        first = {"i": "İ", "ı": "I"}.get(first, first.upper())
    return first + lower[1:]


def short_company_name(full_name: str) -> str:
    """'ALCANEX YAZILIM VE TEKNOLOJİ ANONİM ŞİRKETİ' -> 'Alcanex'."""
    words = re.split(r"\s+", (full_name or "").strip())
    picked: list[str] = []
    for w in words:
        # "12 YAZILIM" gibi sadece sayı/çok kısa bir ilk kelimede bir kelime daha al.
        weak_start = len(picked) == 1 and (picked[0].isdigit() or len(picked[0]) <= 2)
        if _fold(w) in _GENERIC_FOLDED and picked and not weak_start:
            break
        picked.append(w.strip(","))
        if len(picked) >= 3:
            break
    name = " ".join(picked) or full_name
    if name.isupper():
        name = " ".join(_tr_title(w) for w in name.split())
    return name


# Otomatik kısaltmanın bozduğu adlar için elle düzeltmeler.
NAME_OVERRIDES = {
    "Ibtech": "IBTech", "Kent Kart": "Kentkart", "Siskon Endüstriyel Otomasyon": "Siskon",
    "Tasecs İklimlendirme": "Tasecs", "Sistematik İnovasyon Yön.": "Sistematik İnovasyon",
    "Kerim Koral Kim": "Kim Bilişim", "Smartict": "SmartICT", "Wims": "WIMS", "Groupshift": "GroupShift",
    # 23.11.2026 Ege Teknopark / ODTÜ Teknokent önizlemesinden
    "Acilim Özel": "Acilim Özel Sağlık", "Ema": "Dopigo", "Üni-pa": "Unipa",
    "Rhodark Tarım": "Rhodark", "Solicaria Agro": "Solicaria", "Agro Synergos Tarim": "Agro Synergos",
    "Age Otomasyon Faaliyetleri": "Age Otomasyon", "Ankaref İnovasyon": "Ankaref",
    "Arkheon Simülasyon": "Arkheon", "Arlentus Kontrol": "Arlentus", "Arvento Mobil": "Arvento",
    "Avez": "Enocta", "Aydin": "AYESAŞ", "Ayyazilim": "Ayyazılım", "Begin TO Beyond": "Begin to Beyond",
    "Fabulab Eğitim": "Fabulab", "Farmlabs Tarim": "Farmlabs", "GA Telesis Digital": "GA Telesis",
    "Güneydoğu Telekom İNT": "Güneydoğu Telekom", "Issd": "ISSD", "İ4 İnşaat": "i4",
    "İhale": "İhalePro", "İnvicta - İnternet": "Invicta", "Kalitte Profesyonel": "Kalitte",
    "Kobaküs Ödeme": "Kobaküs", "Lentatek Uzay Havacılık": "Lentatek", "MAY Siber": "May Siber",
    "Nart": "TechNarts", "Odtü": "METUnic", "Optiyol Karar Destek": "Optiyol",
    "RAW Banana Studio": "Raw Banana Studio", "Rush Otomasyon": "Rush", "SDT Uzay": "SDT",
    "Sebit Eğitim": "Sebit", "Vlmedia": "VLMedia", "Yildirim": "Yıldırım Elektronik",
    "Acıbadem": "Acıbadem Teknoloji", "BTS Kurumsal": "BTS", "Electravis": "Solarvis",
    "Gclab": "GCLab", "Icterra": "ICterra", "Codeminer Yüksek": "Codeminer",
}


def build_email(company: Company) -> tuple[str, str]:
    """(konu, gövde) döndürür."""
    short = short_company_name(company.name)
    short = NAME_OVERRIDES.get(short, short)
    park_name, city_line = SOURCE_INFO.get(
        company.source or "", (company.source_name or "teknopark", DEFAULT_CITY_LINE)
    )

    if company.source in ("teknopark_ankara", "bilkent_cyberpark", "odtu_teknokent") and any(
        w in _fold(company.name) for w in _DEFENSE_WORDS
    ):
        city_line = ANKARA_ONSITE_LINE

    subject = f"Backend Developer başvurusu – {SENDER_NAME}"

    body = f"""Merhaba {short} ekibi,

Ben Tunahan Başar. Isparta Uygulamalı Bilimler Üniversitesi Bilgisayar Mühendisliği son sınıftayım, Şubat 2027'de mezun oluyorum. {park_name} firmalarına bakarken sizi gördüm. Backend ya da yazılım geliştirme tarafında açık veya yakında açılacak bir pozisyonunuz varsa değerlendirilmek isterim.

Şu an ErgoSafePartner'da stajyer mühendisim. Forklift güvenliği üzerine bir platformun web tarafında çalışıyorum ve yeni backend'ini Java ve Spring Boot ile yazıyorum. Daha önce i2i Systems'ta stajyer olarak Spring Boot ile bir müşteri web uygulaması geliştirdim. Yapay zeka destekli bir radyoloji asistanıyla SolveX AI Hackathon 2026'da üçüncü olduk.

{city_line} Ocak'ta başlamamı isterseniz Ocak'ta stajyer olarak başlayıp Şubat'ta tam zamanlıya geçebilirim; istemezseniz Şubat'ta doğrudan tam zamanlı başlayabilirim. CV'm ekte.

Saygılarımla,
{SENDER_NAME}
{SENDER_PHONE} · {SENDER_EMAIL}
GitHub: {GITHUB} · Portfolyo: {PORTFOLIO} · LinkedIn: {LINKEDIN}
"""
    return subject, body
