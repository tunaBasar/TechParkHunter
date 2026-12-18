"""Gmail SMTP üzerinden e-posta gönderimi.

Google hesabında normal şifre yerine 2FA açıp oluşturulan bir "Uygulama
Şifresi" (App Password) kullanılır. Bu servis LLM/AI çağrısı yapmaz — sadece
önceden hazırlanmış bir konu + gövde metnini SMTP ile gönderir.
"""

import aiosmtplib
from aiosmtplib.errors import (
    SMTPAuthenticationError,
    SMTPConnectError,
    SMTPException,
    SMTPResponseException,
    SMTPTimeoutError,
)
from email.message import EmailMessage
from email.utils import formataddr

from app.config import Settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

SMTP_HOSTNAME = "smtp.gmail.com"
SMTP_PORT = 587
SEND_TIMEOUT_SECONDS = 30


class EmailServiceError(Exception):
    """Raised when the email service cannot send a message."""


class EmailNotSentError(EmailServiceError):
    """Bağlantı, TLS ya da giriş aşamasında kesildi: mail sunucuya hiç iletilmedi, tekrar denemek güvenli.
    Mesaj kullanıcıya gösterilecek kısa nedendir; ayrıntı günlüğe yazılır."""


def connect_error_text(exc: BaseException) -> str:
    """Bağlantı aşaması hatasının kullanıcıya gösterilecek kısa Türkçe nedeni."""
    t = str(exc).lower()
    if any(k in t for k in ("name resolution", "name or service", "nodename", "getaddrinfo",
                            "network is unreachable", "no route", "connection refused")):
        return "İnternet bağlantısı yok ya da Gmail'e ulaşılamıyor."
    if isinstance(exc, SMTPTimeoutError) or "timed out" in t or "timeout" in t:
        return "Gmail'e bağlanırken zaman aşımı oldu. Bağlantı yavaş ya da yok."
    return "Gmail bağlantıyı kesti. Sorun sürerse Gmail uygulama şifresini kontrol et."


class EmailService:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def is_configured(self) -> bool:
        return bool(self.settings.GMAIL_ADDRESS and self.settings.GMAIL_APP_PASSWORD)

    async def send_email(
        self,
        to: str,
        subject: str,
        body: str,
        attachments: list[tuple[bytes, str]] | None = None,
        from_name: str | None = None,
    ) -> None:
        """`attachments`: [(pdf_bytes, dosya_adı), ...] (application/pdf)."""
        if not self.is_configured:
            raise EmailServiceError(
                "Gmail gönderimi yapılandırılmamış. .env dosyasında "
                "GMAIL_ADDRESS ve GMAIL_APP_PASSWORD ayarlarını doldurun."
            )

        message = EmailMessage()
        message["From"] = (
            formataddr((from_name, self.settings.GMAIL_ADDRESS))
            if from_name
            else self.settings.GMAIL_ADDRESS
        )
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        for content, filename in attachments or []:
            message.add_attachment(
                content, maintype="application", subtype="pdf", filename=filename
            )

        client = aiosmtplib.SMTP(hostname=SMTP_HOSTNAME, port=SMTP_PORT, start_tls=True,
                                 timeout=SEND_TIMEOUT_SECONDS)
        try:
            # 1. aşama: bağlantı, TLS ve giriş. Burada kopan mail hiç iletilmemiştir.
            try:
                await client.connect()
                await client.login(self.settings.GMAIL_ADDRESS, self.settings.GMAIL_APP_PASSWORD)
            except SMTPAuthenticationError:
                raise
            except (SMTPException, OSError) as exc:
                logger.error(f"Gmail SMTP bağlantı hatası (mail iletilmedi): {exc}")
                raise EmailNotSentError(connect_error_text(exc)) from exc
            # 2. aşama: iletim. Burada kopan mail iletilmiş olabilir, tekrar denenmez.
            await client.send_message(message)
        except EmailNotSentError:
            raise
        except SMTPAuthenticationError as exc:
            logger.error(f"Gmail kimlik doğrulama hatası: {exc}")
            raise EmailServiceError(
                "Gmail kimlik doğrulaması başarısız. GMAIL_ADDRESS ve "
                "GMAIL_APP_PASSWORD değerlerini kontrol edin (normal şifre "
                "değil, Uygulama Şifresi olmalı)."
            ) from exc
        except (SMTPConnectError, SMTPTimeoutError) as exc:
            logger.error(f"Gmail SMTP bağlantı hatası: {exc}")
            raise EmailServiceError(
                f"Gmail SMTP sunucusuna bağlanılamadı: {exc}"
            ) from exc
        except SMTPResponseException as exc:
            logger.error(f"Gmail SMTP yanıt hatası: {exc}")
            raise EmailServiceError(f"Gmail e-postayı reddetti: {exc}") from exc
        except SMTPException as exc:
            logger.error(f"Gmail SMTP hatası: {exc}")
            raise EmailServiceError(f"E-posta gönderilemedi: {exc}") from exc
        finally:
            try:
                if client.is_connected:
                    await client.quit()
            except Exception:  # noqa: BLE001  kapanış hatası gönderimi etkilemez
                client.close()
