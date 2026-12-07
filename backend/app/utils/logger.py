import logging

logging.basicConfig(
    level=logging.DEBUG,
    format="[%(asctime)s] %(levelname)s - %(name)s - %(message)s",
)
# Bu kütüphaneler DEBUG seviyesinde her SQL/HTTP adımını yazıp log'u boğuyor.
for _noisy in ("aiosqlite", "asyncio", "urllib3", "httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
