"""Claude Desktop yapılandırması: claude_desktop_config.json'a `techparkhunter` girdisi.

- Yol OS'e göre: Linux ~/.config/Claude, macOS ~/Library/Application Support/Claude,
  Windows %APPDATA%\\Claude. Testler `TPH_CLAUDE_CONFIG_DIR` ya da `config_path=` ile geçici dizin verir.
- Yazmadan önce zaman damgalı yedek alır; diğer `mcpServers` girdilerine ve üst düzey alanlara dokunmaz.
- Dosya geçersiz JSON ise HİÇ yazmaz, ConfigError fırlatır.
- Yazma atomiktir (geçici dosya + replace).
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

SERVER_NAME = "techparkhunter"
MODULE = "app.mcp.stdio"
FILE_NAME = "claude_desktop_config.json"
BACKEND_DIR = Path(__file__).resolve().parents[2]


class ConfigError(RuntimeError):
    """Yapılandırma okunamadı/yazılamadı; dosya değiştirilmedi."""


# Claude Desktop'un (Electron) kendi yazdığı dosyalar: klasörün gerçekten kullanıldığını gösterir.
_LIVE_FILES = ("Preferences", "config.json", "Local State")


def _last_used(folder: Path) -> float:
    """Claude Desktop'un bu klasörü en son kullandığı an; hiç kullanmadıysa 0."""
    times = [0.0]
    for name in _LIVE_FILES:
        try:
            times.append((folder / name).stat().st_mtime)
        except OSError:
            pass
    return max(times)


def _windows_dir(env: dict, home: Path) -> Path:
    """Microsoft Store (MSIX) sürümü verisini %APPDATA% dışında tutar: en son kullanılan klasör seçilir."""
    default = Path(env.get("APPDATA") or str(home / "AppData" / "Roaming")) / "Claude"
    local = Path(env.get("LOCALAPPDATA") or str(home / "AppData" / "Local"))
    try:
        store = [*(local / "Claude-Data").glob("[Cc]laude_*"),
                 *(p / "LocalCache" / "Roaming" / "Claude" for p in (local / "Packages").glob("Claude_*"))]
    except OSError:
        store = []
    return max([default, *store], key=_last_used)  # hiçbiri kullanılmamışsa varsayılan


def config_dir(platform: str | None = None, env: dict | None = None, home: Path | None = None) -> Path:
    env = os.environ if env is None else env
    if env.get("TPH_CLAUDE_CONFIG_DIR"):
        return Path(env["TPH_CLAUDE_CONFIG_DIR"])
    platform = platform or sys.platform
    home = home or Path.home()
    if platform.startswith("win"):
        return _windows_dir(env, home)
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Claude"
    base = env.get("XDG_CONFIG_HOME") or str(home / ".config")
    return Path(base) / "Claude"


def config_path(**kw) -> Path:
    return config_dir(**kw) / FILE_NAME


def is_bundled_python(prefix: str | Path | None = None) -> bool:
    """Windows kurulum paketine gömülü Python mı (`<uygulama>/python`)? O zaman uv'ye düşülmez."""
    try:
        return Path(prefix or sys.prefix).resolve() == (BACKEND_DIR.parent / "python").resolve()
    except OSError:
        return False


def server_entry(data_dir: str | Path, app_url: str = "") -> dict:
    """Sunucu girdisi. Sanal ortamın python'u varsa onu, yoksa uv'nin mutlak yolunu kullanır."""
    # PYTHONUTF8: Windows'ta varsayılan kodlama cp1252/cp1254; Türkçe günlük ve dosyalar UTF-8 kalsın.
    env = {"DATA_DIR": str(Path(data_dir).expanduser().resolve()), "PYTHONUNBUFFERED": "1", "PYTHONUTF8": "1"}
    if app_url:
        env["TPH_APP_URL"] = app_url.rstrip("/")
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    uv = shutil.which("uv")
    if not in_venv and uv and not is_bundled_python():
        cmd = str(Path(uv).resolve())
        args = ["run", "--directory", str(BACKEND_DIR), "python", "-m", MODULE]
    else:
        cmd = str(Path(sys.executable).absolute())
        args = ["-m", MODULE]
        env["PYTHONPATH"] = str(BACKEND_DIR)
    return {"command": cmd, "args": args, "cwd": str(BACKEND_DIR), "env": env}


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    raw = path.read_text(encoding="utf-8")
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"{path} geçerli JSON değil (satır {exc.lineno}); dosyaya dokunulmadı.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise ConfigError(f"{path} beklenen biçimde değil; dosyaya dokunulmadı.")
    return data


def status(path: Path | None = None) -> dict:
    path = path or config_path()
    out = {"config_path": str(path), "exists": path.exists(), "connected": False,
           "valid": True, "entry": None, "error": ""}
    try:
        entry = _read(path).get("mcpServers", {}).get(SERVER_NAME)
    except ConfigError as exc:
        out.update(valid=False, error=str(exc))
        return out
    if entry:
        out.update(connected=True, entry={k: entry.get(k) for k in ("command", "args", "cwd")})
    return out


def connect(data_dir: str | Path, app_url: str = "", path: Path | None = None) -> dict:
    """Girdiyi ekler/günceller. Dönüş: {ok, connected, config_path, backup_path, changed, created}."""
    path = path or config_path()
    data = _read(path)
    entry = server_entry(data_dir, app_url)
    servers = data.setdefault("mcpServers", {})
    changed = servers.get(SERVER_NAME) != entry
    backup = None
    if path.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup = path.with_name(f"{path.name}.bak-{stamp}")
        shutil.copy2(path, backup)
    servers[SERVER_NAME] = entry
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        raise ConfigError(f"{path} yazılamadı: {exc}") from exc
    return {"ok": True, "connected": True, "config_path": str(path), "backup_path": str(backup) if backup else None,
            "changed": changed, "created": backup is None,
            "mesaj": "Claude Desktop'u tamamen kapatıp yeniden başlat."}
