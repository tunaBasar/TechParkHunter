import sys
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings

DEFAULT_PORT = 8765


def default_data_dir() -> str:
    """Kullanıcının OS'e özgü veri dizini (env DATA_DIR üstündür).
    Linux ~/.local/share/techparkhunter, macOS ~/Library/Application Support/TechParkHunter,
    Windows %APPDATA%\\TechParkHunter."""
    from platformdirs import user_data_dir

    name = "techparkhunter" if sys.platform.startswith("linux") else "TechParkHunter"
    return user_data_dir(name, appauthor=False, roaming=True)


def default_web_dist() -> str:
    return str(Path(__file__).resolve().parents[2] / "web" / "dist")


class Settings(BaseSettings):
    APP_NAME: str = "TechPark Hunter"
    DEBUG: bool = True
    DATA_DIR: str = default_data_dir()
    DATABASE_URL: str = "techpark_hunter.db"

    # Gmail SMTP ile e-posta gönderimi için. GMAIL_APP_PASSWORD, Google
    # hesabında 2FA açıp oluşturulan bir "Uygulama Şifresi"dir (normal Google
    # şifresi değildir). Bu ayarlar boşsa e-posta gönderme özelliği devre
    # dışı kalır ve anlamlı bir hata mesajı döner.
    GMAIL_ADDRESS: str = ""
    GMAIL_APP_PASSWORD: str = ""

    # Otomasyon tarayıcısının kalıcı profili (girişli oturumlar burada kalır).
    BROWSER_PROFILE_DIR: str = "data/browser_profile"

    # Onaylanan iş alarmlarını sitede gerçekten kurar (varsayılan kapalı).
    ALERTS_LIVE_SETUP: bool = False

    # Başvuru maillerine eklenen CV (arayüz ve scripts/send_batch aynı dosyayı
    # kullanır). Dosya yoksa arayüzden mail gönderilmez; çünkü v2 şablonu
    # "CV'm ekte" diyor.
    CV_PATH: str = ""  # yerel kullanıcı için tenancy: users/1/profile/cv.pdf
    CV_ATTACHMENT_NAME: str = "CV.pdf"

    # İlana özel CV'lerin kaynağı (onaylı maddeler). Repoya girmez.
    CV_INVENTORY_PATH: str = "data/profile/cv_inventory.yaml"

    # Yerel masaüstü: yalnız bu makineye bağlanır. Port doluysa sonraki boş port seçilir.
    HOST: str = "127.0.0.1"
    PORT: int = DEFAULT_PORT
    # Geliştirme sunucusu (expo start --web) gibi ek kaynaklar, virgülle.
    ALLOWED_ORIGINS: str = "http://localhost:8081,http://127.0.0.1:8081"
    # Derlenmiş web arayüzü (npx expo export -p web); yoksa yalnız API sunulur.
    WEB_DIST: str = default_web_dist()

    class Config:
        env_file = ".env"
        extra = "ignore"  # eski sunucu .env'lerinin kaldırılmış AUTH/MCP ayarları zararsızdır

    @field_validator("DATA_DIR", mode="before")
    @classmethod
    def _empty_data_dir(cls, v):
        # .env'de boş DATA_DIR= satırı geçerli dizini veri dizini yapmasın.
        return v if (v or "").strip() else default_data_dir()

    def __getattribute__(self, name: str):
        # Kullanıcıya ait yollar istek bağlamına göre çözülür (app/platform/tenancy.py).
        # Yalnızca bu beş alan; pydantic doğrulaması ve env yüklemesi etkilenmez.
        if name in _CONTEXT_FIELDS:
            from app.platform.tenancy import resolve_setting

            return resolve_setting(name, object.__getattribute__(self, "__dict__")[name])
        return super().__getattribute__(name)


_CONTEXT_FIELDS = frozenset({"DATA_DIR", "DATABASE_URL", "CV_INVENTORY_PATH",
                             "BROWSER_PROFILE_DIR", "CV_PATH"})


settings = Settings()
