from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    APP_NAME: str = "TechPark Hunter"
    DEBUG: bool = True
    DATA_DIR: str = "data"
    DATABASE_URL: str = "techpark_hunter.db"

    # Gmail SMTP ile e-posta gönderimi için. GMAIL_APP_PASSWORD, Google
    # hesabında 2FA açıp oluşturulan bir "Uygulama Şifresi"dir (normal Google
    # şifresi değildir). Bu ayarlar boşsa e-posta gönderme özelliği devre
    # dışı kalır ve anlamlı bir hata mesajı döner.
    GMAIL_ADDRESS: str = ""
    GMAIL_APP_PASSWORD: str = ""

    # Başvuru maillerine eklenen CV (arayüz ve scripts/send_batch aynı dosyayı
    # kullanır). Dosya yoksa arayüzden mail gönderilmez; çünkü v2 şablonu
    # "CV'm ekte" diyor.
    CV_PATH: str = "~/Desktop/job/CV.pdf"
    CV_ATTACHMENT_NAME: str = "Tunahan_Basar_CV.pdf"

    # İlana özel CV'lerin kaynağı (onaylı maddeler). Repoya girmez.
    CV_INVENTORY_PATH: str = "data/profile/cv_inventory.yaml"

    class Config:
        env_file = ".env"


settings = Settings()
