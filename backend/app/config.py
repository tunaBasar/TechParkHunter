from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "TechPark Hunter"
    DEBUG: bool = True
    DATA_DIR: str = "data"
    APK_DIR: str = "/app/apk"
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
    CV_PATH: str = "~/Desktop/job/CV.pdf"
    CV_ATTACHMENT_NAME: str = "Tunahan_Basar_CV.pdf"

    # İlana özel CV'lerin kaynağı (onaylı maddeler). Repoya girmez.
    CV_INVENTORY_PATH: str = "data/profile/cv_inventory.yaml"

    # Platform: giriş zorunluluğu ve CORS (virgülle ayrılmış kaynaklar).
    AUTH_REQUIRED: bool = True
    ALLOWED_ORIGINS: str = "http://localhost:5173"
    # X-Forwarded-For'a yalnızca bu proxy adreslerinden/ağlardan gelen isteklerde güvenilir.
    TRUSTED_PROXIES: str = "127.0.0.1,::1"
    TPH_SETUP_CODE: str = ""
    # MCP bağlayıcısının genel (HTTPS) adresi, sonunda / olmadan; örn. https://api.alanadin.com
    MCP_PUBLIC_URL: str = ""

    class Config:
        env_file = ".env"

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
