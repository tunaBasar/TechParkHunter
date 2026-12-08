"""Canlı görünümü GERÇEK backend'e karşı uçtan uca dener (gerçek site yok, giriş yok).

Çalıştırma (repo kökünden):
    cd backend && uv run python ../mobile/scripts/live_check.py

Ne yapar:
- backend/techpark_hunter.db ve backend/data'yı (browser_profile hariç) scratch dizine
  (~/.jcode/scratch/mobile_live) KOPYALAR, giriş tablolarını kopyada sıfırlar.
- Backend'i AUTH_REQUIRED=true ile scratch üzerinde başlatır (live_backend.py: app.main:app,
  tek fark: tarayıcı headless ve `linkedin` giriş adresi yerel fixture formuna
  (backend/tests/fixtures/apply/single_page.html) yönlendirilir; denetim için
  /__check/* uçları eklenir). İlk kurulumu API ile yapar.
- POST /api/live/login ile gerçek uçtan canlı oturum açar, GET /api/live/{id} biçimini
  (kind/site) kontrol eder.
- Mobil istemcinin kendi kodunu (src/features/live/geometry.ts + protocol.ts) kullanan
  Node istemcisini (live_ws_client.ts) çalıştırır: kareler gelir mi, telefon sahnesinde
  (letterbox + 2x yakınlaştırma) hesaplanan dokunma sayfada doğru öğeye tıklar mı, metin ve
  tuş gider mi, kötü token 4401 ile kapanır mı.
Çıkış kodu: hata yoksa 0.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
MOBILE = ROOT / "mobile"
SCRATCH = Path(os.environ.get("MOBILE_LIVE_DIR", Path.home() / ".jcode/scratch/mobile_live"))
PASSWORD = "live-check-password-123"
FIXTURE = BACKEND / "tests/fixtures/apply/single_page.html"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method: str, url: str, body=None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw.decode(errors="replace")


def wait_http(url: str, timeout: float = 90) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=2)
            return
        except urllib.error.HTTPError:
            return
        except Exception:
            time.sleep(0.4)
    raise RuntimeError(f"{url} açılmadı")


def prepare_scratch() -> tuple[Path, Path]:
    shots = SCRATCH / "shots"
    keep = shots.exists()
    for p in SCRATCH.glob("*"):
        if p.name == "shots":
            continue
        shutil.rmtree(p) if p.is_dir() else p.unlink()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    if not keep:
        shots.mkdir()
    data = SCRATCH / "data"
    shutil.copytree(BACKEND / "data", data, ignore=shutil.ignore_patterns("browser_profile*"))
    db = SCRATCH / "techpark_hunter.db"
    shutil.copy2(BACKEND / "techpark_hunter.db", db)
    for p in [db, *data.glob("*.db")]:
        with sqlite3.connect(p) as c:
            for t in ("auth_user", "auth_tokens"):
                try:
                    c.execute(f"DELETE FROM {t}")
                except sqlite3.OperationalError:
                    pass
    (data / "setup_code.txt").unlink(missing_ok=True)
    return data, db


def main() -> int:
    data, db = prepare_scratch()
    port = free_port()
    api = f"http://127.0.0.1:{port}"
    env = {**os.environ, "DATA_DIR": str(data), "DATABASE_URL": str(db), "AUTH_REQUIRED": "true",
           "BROWSER_PROFILE_DIR": str(SCRATCH / "browser_profile"), "TPH_SETUP_CODE": "",
           "CV_INVENTORY_PATH": str(data / "profile/cv_inventory.yaml"), "ALERTS_LIVE_SETUP": "false",
           "LIVE_CHECK_FIXTURE": FIXTURE.as_uri(), "PYTHONPATH": str(BACKEND)}
    log = open(SCRATCH / "backend.log", "w")
    proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("live_backend.py")), str(port)],
                            cwd=BACKEND, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    errors: list[str] = []
    try:
        wait_http(f"{api}/api/auth/status")
        code = (data / "setup_code.txt").read_text().strip()
        st, res = http("POST", f"{api}/api/auth/setup", {"password": PASSWORD, "setup_code": code})
        assert st == 200, (st, res)
        token = res["token"]
        http("PUT", f"{api}/api/settings", {"collect_times": []}, token)

        st, res = http("GET", f"{api}/api/live/sessions")
        if st != 401:
            errors.append(f"girişsiz GET /api/live/sessions -> {st} (401 bekleniyor)")
        t0 = time.time()
        st, res = http("POST", f"{api}/api/live/login", {"site": "linkedin"}, token)
        assert st == 200, (st, res)
        sid = res["session_id"]
        print(f"oturum açıldı: {sid} ({time.time() - t0:.1f} sn)")
        st, info = http("GET", f"{api}/api/live/{sid}", token=token)
        print("GET /api/live/{id}:", {k: info.get(k) for k in ("kind", "site", "state")})
        if info.get("kind") != "login" or info.get("site") != "linkedin":
            errors.append(f"info kind/site beklenmedik: {info}")

        out = MOBILE / "node_modules/.cache/live_check"
        subprocess.run(["npx", "tsc", "--outDir", str(out), "--rootDir", ".", "--module", "commonjs", "--target", "es2022",
                        "--moduleResolution", "node10", "--ignoreDeprecations", "6.0",
                        "--skipLibCheck", "--esModuleInterop", "--types", "node", "--ignoreConfig",
                        "scripts/live_ws_client.ts"], cwd=MOBILE, check=True)
        r = subprocess.run(["node", str(out / "scripts/live_ws_client.js")],
                           cwd=MOBILE, env={**os.environ, "API": api, "TOKEN": token, "SID": sid,
                                            "SHOTS": str(SCRATCH / "shots")},
                           capture_output=True, text=True, timeout=180)
        print(r.stdout.rstrip())
        if r.returncode != 0:
            errors.append(f"ws istemcisi başarısız ({r.returncode}): {r.stderr[-2000:]}")

        st, _ = http("DELETE", f"{api}/api/live/{sid}", token=token)
        st2, info = http("GET", f"{api}/api/live/{sid}", token=token)
        print("kapatma:", st, "->", info.get("state") if isinstance(info, dict) else info)
        if st != 200 or (isinstance(info, dict) and info.get("state") != "closed"):
            errors.append(f"oturum kapanmadı: {st} {info}")
    except Exception as exc:  # noqa: BLE001
        errors.append(f"{type(exc).__name__}: {exc}")
    finally:
        proc.terminate()
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()
    print("\nSONUÇ:", "BAŞARILI" if not errors else "HATALAR")
    for e in errors:
        print(" -", e)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
