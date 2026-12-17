"""Sürüm paketinin kurulum sonrası duman testi (Linux ve Windows, CI).

Kurulu arka ucu geçici bir veri dizininde başlatır (`python -m app.serve`), yerel uçları ve
Claude Desktop'un kullandığı stdio MCP girişini dener, sonra durdurur. Gerçek kullanıcı verisine,
ağa ve yapay zekaya dokunmaz. Kullanım (backend dizininde): `.venv/bin/python ../scripts/release/smoke.py`.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

# Arka uç dizini: varsayılan bu deponun backend'i; kurulu paket için `--backend <yol>`.
BACKEND = Path(__file__).resolve().parents[2] / "backend"
if "--backend" in sys.argv:
    BACKEND = Path(sys.argv[sys.argv.index("--backend") + 1]).resolve()


def get(url: str) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"Host": "127.0.0.1"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.read()


async def mcp_tools(env: dict) -> list[str]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=["-m", "app.mcp.stdio"], cwd=str(BACKEND), env=env)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await asyncio.wait_for(s.initialize(), 120)
            names = [t.name for t in (await s.list_tools()).tools]
            res = await s.call_tool("search_jobs", {})
            assert not res.isError if hasattr(res, "isError") else not res.is_error
            return names


def main() -> int:
    data = Path(tempfile.mkdtemp(prefix="tph-smoke-"))
    env = {**os.environ, "DATA_DIR": str(data), "PYTHONUNBUFFERED": "1",
           "TPH_CLAUDE_CONFIG_DIR": str(data / "claude_cfg")}
    log = open(data / "serve.log", "wb")
    proc = subprocess.Popen([sys.executable, "-m", "app.serve", "--port", "18765"], cwd=str(BACKEND), env=env,
                            stdout=log, stderr=subprocess.STDOUT)
    try:
        url = None
        for _ in range(240):
            if proc.poll() is not None:
                raise SystemExit("arka uç başlamadı:\n" + (data / "serve.log").read_text(errors="replace")[-3000:])
            rt = data / "server.json"
            if rt.exists():
                try:
                    url = json.loads(rt.read_text())["url"]
                    if get(url + "/health")[0] == 200:
                        break
                except Exception:  # noqa: BLE001
                    pass
            time.sleep(0.5)
        else:
            raise SystemExit("arka uç zamanında hazır olmadı")
        checks = {"/health": b"techparkhunter", "/": b"<", "/api/jobs/": b"[", "/api/humanize/settings": b"prompt",
                  "/api/claude-desktop/status": b"server_name", "/api/cv": b"present"}
        for path, marker in checks.items():
            status, body = get(url + path)
            assert status == 200 and marker in body, (path, status, body[:200])
            print("ok", path)
        assert b"expo export" not in get(url + "/")[1], "web/dist yok"
        names = asyncio.run(mcp_tools(env))
        assert "search_jobs" in names and "app_api" in names, names
        print("ok mcp", len(names), "araç")
    finally:
        proc.terminate()
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
    print("duman testi geçti")
    return 0


if __name__ == "__main__":
    sys.exit(main())
