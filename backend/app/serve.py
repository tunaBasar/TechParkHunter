"""Yerel arka ucu başlatır: `uv run python -m app.serve [--port N] [--print-port]`.

127.0.0.1'e bağlanır. Varsayılan port (PORT, 8765) doluysa sonraki boş port seçilir.
Çalışan sürecin adresi DATA_DIR/server.json'a yazılır (başlatıcı ikinci açılışta
yalnız pencere açmak için okur) ve kapanışta silinir.
"""

from __future__ import annotations

import argparse
import json
import os
import socket
from pathlib import Path

RUNTIME_FILE = "server.json"


def port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def pick_port(host: str, start: int, tries: int = 20) -> int:
    for p in range(start, start + tries):
        if port_free(host, p):
            return p
    raise RuntimeError(f"{start}-{start + tries - 1} aralığında boş port yok.")


def runtime_path() -> Path:
    from app.platform.tenancy import root_data_dir

    return root_data_dir() / RUNTIME_FILE


def write_runtime(host: str, port: int) -> Path:
    p = runtime_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"url": f"http://{host}:{port}", "port": port, "pid": os.getpid()}))
    return p


def clear_runtime() -> None:
    """Yalnız kendi sürecimizin dosyasını kaldır (uvicorn SIGTERM'i yeniden yükseltebilir)."""
    p = runtime_path()
    try:
        if json.loads(p.read_text()).get("pid") == os.getpid():
            p.unlink(missing_ok=True)
    except (OSError, ValueError):
        pass


def main(argv: list[str] | None = None) -> None:
    from app.config import settings

    ap = argparse.ArgumentParser(description="TechParkHunter yerel arka uç")
    ap.add_argument("--port", type=int, default=settings.PORT)
    ap.add_argument("--print-port", action="store_true", help="Seçilecek portu yazıp çık")
    args = ap.parse_args(argv)
    host = "127.0.0.1"  # masaüstü güvenlik sınırı: env HOST bunu dış ağa açamaz
    port = pick_port(host, args.port)
    if args.print_port:
        print(port)
        return
    import uvicorn

    rt = write_runtime(host, port)
    try:
        uvicorn.run("app.main:app", host=host, port=port, log_level="info")
    finally:
        clear_runtime()


if __name__ == "__main__":
    main()
