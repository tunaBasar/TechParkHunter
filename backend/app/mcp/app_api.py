"""Claude Desktop'un uygulamanın kendi API'sini kullanması: uç listesi, uç ayrıntısı, çağrı.

İstekler kullanıcının bilgisayarında çalışan uygulamaya (DATA_DIR/server.json adresi) HTTP ile
gider; böylece arama, tarama gibi arka plan işleri uygulamada çalışır ve pencerede görünür.
Uygulama kapalıysa pencere açmadan arka ucu başlatır.

Kapalı kalan uçlar (POLICY): gönderme, onaylayıp gönderime sokma, gönderimi sürdürme (kural 1),
sırları yazma/silme ve sağlayıcı anahtarı ekleme (kural 4: anahtar yapay zekadan geçmez),
tüm veriyi dışa/içe aktarma. Gelecekte eklenen uçlar da
yoldaki send/submit/approve kalıplarıyla kapanır.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
MAX_CHARS = 60000
CONTRACT = Path(__file__).resolve().parents[3] / "docs" / "api_contract.md"

# (yöntem kalıbı, yol kalıbı, neden). Yol, sorgu dizesi olmadan ve sondaki / atılmış hâlde eşleşir.
POLICY: list[tuple[str, str, str]] = [
    (r".*", r"/api/ai/send-email", "Gönderim kullanıcının: uygulamada onaylanır."),
    (r".*", r"/api/queue/approve", "Onay (ve ardından gönderim) kullanıcının: uygulamada onaylanır."),
    (r".*", r"/api/queue/linkedin/resume", "Gönderimi sürdürmek kullanıcının işi."),
    (r".*", r"/api/queue/retry-now", "Gönderimi yeniden başlatmak kullanıcının işi."),
    (r"PUT|POST|PATCH|DELETE", r"/api/secrets(/.*)?", "Sırlar ve anahtarlar yapay zekadan geçmez: uygulamaya kendin gir."),
    (r"POST", r"/api/ai/providers", "Sağlayıcı anahtarı yapay zekadan geçmez: uygulamada Sağlayıcılar'dan ekle."),
    (r".*", r"/api/(export|import)", "Tüm veriyi dışa/içe aktarma uygulamadan yapılır."),
    # Gelecekteki uçlar için genel kalıplar (alarm onayı gönderim değildir, açık kalır).
    (r".*", r"/api/(?!alerts/).*(send|submit|approve).*", "Gönderme ve onay kullanıcının."),
]


def _norm(path: str) -> str:
    p = path.split("?", 1)[0]
    return p.rstrip("/") or "/"


def blocked(method: str, path: str) -> str | None:
    """Kapalıysa nedeni, açıksa None."""
    m, p = method.upper(), _norm(path)
    for mp, pp, why in POLICY:
        if re.fullmatch(mp, m) and re.fullmatch(pp, p):
            return why
    return None


def check_path(path: str) -> str:
    p = (path or "").strip()
    if not p.startswith("/api/") or "//" in p or "\\" in p or "#" in p:
        raise ValueError("Yol /api/ ile başlamalı (ör. /api/search-plan).")
    bare = p.split("?", 1)[0]
    # Yüzde kodlaması kapalı uç denetimini atlatmasın (sunucu yolu çözerek eşler).
    if "%" in bare or any(seg in ("..", ".") for seg in bare.split("/")):
        raise ValueError("Geçersiz yol.")
    return p


# --- çalışan uygulamanın adresi ------------------------------------------------------------

def _healthy(url: str) -> bool:
    try:
        r = httpx.get(f"{url}/health", timeout=2, trust_env=False)
        return r.status_code == 200 and r.json().get("app") == "techparkhunter"
    except (httpx.HTTPError, ValueError):
        return False


def running_url() -> str | None:
    from app.serve import runtime_path

    try:
        url = json.loads(runtime_path().read_text())["url"]
    except (OSError, ValueError, KeyError, TypeError):
        url = None
    if url and _healthy(url):
        return url
    env = (os.environ.get("TPH_APP_URL") or "").rstrip("/")
    if env and _healthy(env):
        return env
    return None


def _detach_kwargs() -> dict:
    if sys.platform == "win32":
        flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
                 | subprocess.CREATE_NO_WINDOW)
        return {"creationflags": flags}
    return {"start_new_session": True}


def start_backend(wait_s: float = 90) -> str:
    """Pencere açmadan arka ucu başlatır; hazır olunca adresini döner."""
    from app.platform.tenancy import root_data_dir

    root = root_data_dir()
    root.mkdir(parents=True, exist_ok=True)
    backend_dir = Path(__file__).resolve().parents[2]
    with open(root / "techparkhunter.log", "ab") as log:
        # stdout MCP protokolüdür: alt süreç ona asla yazmamalı.
        subprocess.Popen([sys.executable, "-m", "app.serve"], cwd=str(backend_dir),
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                         **_detach_kwargs(), env={**os.environ, "DATA_DIR": str(root), "PYTHONUTF8": "1"})
    deadline = time.monotonic() + wait_s
    while time.monotonic() < deadline:
        url = running_url()
        if url:
            return url
        time.sleep(0.5)
    raise RuntimeError("Uygulama başlatılamadı. TechParkHunter'ı menüden aç ve tekrar dene.")


def app_url(start: bool = True) -> str:
    url = running_url()
    if url:
        return url
    if not start:
        raise RuntimeError("Uygulama çalışmıyor.")
    return start_backend()


def client(base_url: str) -> httpx.AsyncClient:
    """Testler bunu değiştirir (ASGI taşıyıcı)."""
    return httpx.AsyncClient(base_url=base_url, timeout=180, trust_env=False, follow_redirects=False)


# --- uç listesi ve ayrıntı -----------------------------------------------------------------

async def openapi() -> dict:
    async with client(app_url()) as c:
        r = await c.get("/openapi.json")
        r.raise_for_status()
        return r.json()


def endpoints(spec: dict, text: str = "") -> list[dict]:
    out = []
    q = text.strip().lower()
    for path, ops in sorted(spec.get("paths", {}).items()):
        if not path.startswith("/api/"):
            continue
        for method, op in ops.items():
            if method.upper() not in METHODS:
                continue
            summary = op.get("summary") or ""
            if q and q not in path.lower() and q not in summary.lower():
                continue
            why = blocked(method, path)
            out.append({"method": method.upper(), "path": path, "ozet": summary,
                        **({"kapali": why} if why else {})})
    return out


def _resolve(spec: dict, schema: Any, depth: int = 0) -> Any:
    if depth > 4:
        return schema
    if isinstance(schema, dict):
        ref = schema.get("$ref")
        if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
            target = spec.get("components", {}).get("schemas", {}).get(ref.rsplit("/", 1)[-1], {})
            return _resolve(spec, target, depth + 1)
        return {k: _resolve(spec, v, depth + 1) for k, v in schema.items() if k != "title"}
    if isinstance(schema, list):
        return [_resolve(spec, v, depth + 1) for v in schema]
    return schema


def contract_excerpt(path: str, limit: int = 3000) -> str:
    """docs/api_contract.md'de yolun geçtiği bölüm(ler); parametre adları farklı olabilir."""
    try:
        lines = CONTRACT.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    # Parametre adları sözleşmede farklı olabilir ({run_id} / {id}).
    parts = re.split(r"\{[^}]*\}", _norm(path))
    pat = re.compile(r"\{[^}]*\}".join(re.escape(x) for x in parts) + r"(?![\w/-])")
    out: list[str] = []
    for i, line in enumerate(lines):
        if not pat.search(line):
            continue
        start = i
        while start > 0 and not lines[start].startswith("#"):
            start -= 1
        end = i + 1
        while end < len(lines) and not lines[end].startswith("#"):
            end += 1
        block = "\n".join(lines[start:end]).strip()
        if block and block not in out:
            out.append(block)
        if sum(len(b) for b in out) > limit:
            break
    return "\n\n".join(out)[:limit]


def endpoint_info(spec: dict, method: str, path: str) -> dict | None:
    op = (spec.get("paths", {}).get(path) or {}).get(method.lower())
    if op is None:
        return None
    body = (((op.get("requestBody") or {}).get("content") or {}).get("application/json") or {}).get("schema")
    params = [{"ad": p.get("name"), "yer": p.get("in"), "zorunlu": p.get("required", False),
               "tur": _resolve(spec, p.get("schema"))} for p in op.get("parameters", [])]
    multipart = "multipart/form-data" in ((op.get("requestBody") or {}).get("content") or {})
    why = blocked(method, path)
    return {"method": method.upper(), "path": path, "ozet": op.get("summary") or "",
            "parametreler": params, "govde": _resolve(spec, body) if body else None,
            **({"dosya_yukleme": "Bu uç dosya ister; CV için upload_cv, Hayat Belgesi için add_life_document."}
               if multipart else {}),
            **({"kapali": why} if why else {}),
            "sozlesme": contract_excerpt(path)}


# --- çağrı -------------------------------------------------------------------------------

async def call(method: str, path: str, body: Any = None, params: dict | None = None) -> dict:
    method = (method or "").upper()
    if method not in METHODS:
        return {"ok": False, "mesaj": f"Yöntem şunlardan biri olmalı: {', '.join(METHODS)}."}
    try:
        path = check_path(path)
    except ValueError as exc:
        return {"ok": False, "mesaj": str(exc)}
    why = blocked(method, path)
    if why:
        return {"ok": False, "kapali": True, "mesaj": why}
    try:
        base = app_url()
    except RuntimeError as exc:
        return {"ok": False, "mesaj": str(exc)}
    kwargs: dict[str, Any] = {"params": {k: v for k, v in (params or {}).items() if v is not None}}
    if body is not None and method != "GET":
        kwargs["json"] = body
    async with client(base) as c:
        try:
            r = await c.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            return {"ok": False, "mesaj": f"Uygulamaya ulaşılamadı: {type(exc).__name__}."}
    ctype = r.headers.get("content-type", "")
    out: dict[str, Any] = {"ok": r.is_success, "status": r.status_code}
    if "json" in ctype:
        try:
            data = r.json()
        except ValueError:
            data = None
        from app.mcp.tools import scrub

        text = json.dumps(scrub(data), ensure_ascii=False)
        if len(text) > MAX_CHARS:
            out.update(kesildi=True, veri_metni=text[:MAX_CHARS],
                       mesaj="Yanıt uzun; limit/offset ya da süzgeç parametreleriyle daralt.")
        else:
            out["veri"] = scrub(data)
    elif r.content:
        out.update(icerik_turu=ctype, boyut=len(r.content), adres=f"{base}{path}",
                   mesaj="İkili içerik (PDF, resim...). Kullanıcı bu adresi tarayıcıda açabilir.")
    return out
