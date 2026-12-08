"""Sağlayıcı kayıtları ve görev ataması (SQLite) + bağdaştırıcı fabrikası.

Sırlar yalnızca platform `SecretStore`'unda `ai_provider_<id>` adıyla durur;
bu tablolar ve API yanıtları sır içermez. Varsayılan sağlayıcı yoktur.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Callable

from app.ai.providers.api import AnthropicAPIProvider, GeminiAPIProvider, OpenAIAPIProvider
from app.ai.providers.base import (TASKS, Provider, ProviderError, ProviderNotConfigured,
                                   redact)
from app.ai.providers.presets import preset_model
from app.ai.providers.cli import ClaudeCLIProvider, CodexCLIProvider, GeminiCLIProvider
from app.platform.db import connect

ADAPTERS: dict[tuple[str, str], type[Provider]] = {
    ("anthropic", "api_key"): AnthropicAPIProvider,
    ("anthropic", "cli"): ClaudeCLIProvider,
    ("openai", "api_key"): OpenAIAPIProvider,
    ("openai", "cli"): CodexCLIProvider,
    ("gemini", "api_key"): GeminiAPIProvider,
    ("gemini", "cli"): GeminiCLIProvider,
}
# Sır zorunlu mu? Codex/Gemini CLI sunucudaki girişle de çalışabilir.
SECRET_REQUIRED = {("anthropic", "api_key"), ("anthropic", "cli"), ("openai", "api_key"),
                   ("gemini", "api_key")}

CREATE_SQL = [
    """CREATE TABLE IF NOT EXISTS ai_providers (
        id TEXT PRIMARY KEY, type TEXT NOT NULL, mode TEXT NOT NULL, label TEXT NOT NULL,
        model TEXT, status TEXT NOT NULL DEFAULT 'untested', last_error TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS ai_routing (
        task TEXT PRIMARY KEY, provider_id TEXT NOT NULL, model TEXT)""",
]


def init(db_path: str | None = None) -> None:
    with connect(db_path) as c:
        for sql in CREATE_SQL:
            c.execute(sql)
        # Eski şemalı DB'ler için idempotent göç: görev bazlı model sütunu.
        cols = {r[1] for r in c.execute("PRAGMA table_info(ai_routing)").fetchall()}
        if "model" not in cols:
            c.execute("ALTER TABLE ai_routing ADD COLUMN model TEXT")


def secret_name(provider_id: str) -> str:
    return f"ai_provider_{provider_id}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_secrets():
    from app.platform.secrets import get_secret_store

    return get_secret_store()


class ProviderRegistry:
    def __init__(self, db_path: str | None = None, secrets=None):
        self.db_path = db_path
        self._secrets = secrets
        init(db_path)

    @property
    def secrets(self):
        return self._secrets if self._secrets is not None else _default_secrets()

    # --- kayıtlar ---
    def _row(self, r) -> dict:
        return {"id": r["id"], "type": r["type"], "mode": r["mode"], "label": r["label"],
                "model": r["model"], "status": r["status"], "last_error": r["last_error"],
                "has_secret": self.secrets.get(secret_name(r["id"])) is not None,
                "created_at": r["created_at"]}

    def list(self) -> list[dict]:
        with connect(self.db_path) as c:
            rows = c.execute("SELECT * FROM ai_providers ORDER BY created_at").fetchall()
        return [self._row(r) for r in rows]

    def get(self, provider_id: str) -> dict | None:
        with connect(self.db_path) as c:
            r = c.execute("SELECT * FROM ai_providers WHERE id=?", (provider_id,)).fetchone()
        return self._row(r) if r else None

    def add(self, type: str, mode: str, label: str, secret: str | None = None,
            model: str | None = None) -> dict:
        if (type, mode) not in ADAPTERS:
            raise ValueError("Geçersiz sağlayıcı türü ya da modu")
        secret = (secret or "").strip() or None
        if (type, mode) in SECRET_REQUIRED and not secret:
            raise ValueError("Bu sağlayıcı için anahtar/token gerekli")
        rec = self.add_record(type, mode, label, model)
        if secret:
            self.secrets.set(secret_name(rec["id"]), secret)
        return self.get(rec["id"])

    def add_record(self, type: str, mode: str, label: str, model: str | None = None) -> dict:
        """Sırsız kayıt (içe aktarma için). `model` serbest metindir."""
        if (type, mode) not in ADAPTERS:
            raise ValueError("Geçersiz sağlayıcı türü ya da modu")
        model = (model or "").strip()[:100] or None
        pid = uuid.uuid4().hex[:12]
        now = _now()
        with connect(self.db_path) as c:
            c.execute("INSERT INTO ai_providers (id, type, mode, label, model, status, created_at,"
                      " updated_at) VALUES (?,?,?,?,?, 'untested', ?, ?)",
                      (pid, type, mode, (label or f"{type} ({mode})").strip(), model, now, now))
        return self.get(pid)

    def delete(self, provider_id: str) -> bool:
        with connect(self.db_path) as c:
            cur = c.execute("DELETE FROM ai_providers WHERE id=?", (provider_id,))
            c.execute("DELETE FROM ai_routing WHERE provider_id=?", (provider_id,))
        self.secrets.delete(secret_name(provider_id))
        return cur.rowcount > 0

    def set_status(self, provider_id: str, status: str, error: str | None = None) -> None:
        with connect(self.db_path) as c:
            c.execute("UPDATE ai_providers SET status=?, last_error=?, updated_at=? WHERE id=?",
                      (status, error, _now(), provider_id))

    # --- görev ataması ---
    def routing(self) -> dict[str, str | None]:
        with connect(self.db_path) as c:
            rows = c.execute("SELECT task, provider_id FROM ai_routing").fetchall()
        current = {r["task"]: r["provider_id"] for r in rows}
        return {t: current.get(t) for t in TASKS}

    def routing_models(self) -> dict[str, str | None]:
        with connect(self.db_path) as c:
            rows = c.execute("SELECT task, model FROM ai_routing").fetchall()
        current = {r["task"]: r["model"] for r in rows}
        return {t: current.get(t) for t in TASKS}

    def routing_view(self) -> dict:
        """GET /routing gövdesi: {görev: provider_id|null, ..., "models": {görev: model|null}}."""
        return {**self.routing(), "models": self.routing_models()}

    @staticmethod
    def _clean_model(value) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Model metin olmalı")
        value = value.strip()
        if len(value) > 100 or any(ch.isspace() for ch in value):
            raise ValueError("Geçersiz model adı")
        return value or None

    def set_routing(self, mapping: dict[str, str | None],
                    models: dict[str, str | None] | None = None) -> dict[str, str | None]:
        """Görev -> sağlayıcı atar. `models` verilmeyen görevlerde sağlayıcı değiştiyse model
        sıfırlanır (eski sağlayıcının modeli yeni sağlayıcıya sızmaz); sağlayıcı aynıysa korunur."""
        models = models or {}
        unknown = (set(mapping) | set(models)) - set(TASKS)
        if unknown:
            raise ValueError(f"Bilinmeyen görev: {', '.join(sorted(unknown))}")
        for task, pid in mapping.items():
            if pid is not None and not isinstance(pid, str):
                raise ValueError("Sağlayıcı kimliği metin ya da null olmalı")
            if pid and not self.get(pid):
                raise ValueError(f"Sağlayıcı bulunamadı: {pid}")
        cleaned = {t: self._clean_model(m) for t, m in models.items()}
        current = self.routing()
        for task, m in cleaned.items():
            final = mapping[task] if task in mapping else current.get(task)
            if m and not final:
                raise ValueError(f"'{task}' görevine sağlayıcı atanmadan model verilemez")
        with connect(self.db_path) as c:
            for task in set(mapping) | set(cleaned):
                if task in mapping:
                    pid = mapping[task]
                    if not pid:
                        c.execute("DELETE FROM ai_routing WHERE task=?", (task,))
                        continue
                    if task in cleaned:
                        model = cleaned[task]
                    else:
                        model = None
                        if current.get(task) == pid:
                            r = c.execute("SELECT model FROM ai_routing WHERE task=?",
                                          (task,)).fetchone()
                            model = r["model"] if r else None
                    c.execute("INSERT INTO ai_routing (task, provider_id, model) VALUES (?,?,?) "
                              "ON CONFLICT(task) DO UPDATE SET provider_id=excluded.provider_id, "
                              "model=excluded.model", (task, pid, model))
                else:
                    c.execute("UPDATE ai_routing SET model=? WHERE task=?", (cleaned[task], task))
        return self.routing()

    def apply_preset(self, provider_id: str, tasks: list[str] | None = None) -> dict:
        rec = self.get(provider_id)
        if not rec:
            raise LookupError("Sağlayıcı bulunamadı")
        tasks = list(tasks) if tasks else list(TASKS)
        unknown = set(tasks) - set(TASKS)
        if unknown:
            raise ValueError(f"Bilinmeyen görev: {', '.join(sorted(unknown))}")
        self.set_routing({t: provider_id for t in tasks},
                         {t: preset_model(rec["type"], rec["mode"], t) for t in tasks})
        return self.routing_view()

    # --- bağdaştırıcı ---
    def build(self, provider_id: str, model: str | None = None) -> Provider:
        rec = self.get(provider_id)
        if not rec:
            raise ProviderNotConfigured("Atanan sağlayıcı bulunamadı")
        if model:
            rec = {**rec, "model": model}
        return build_provider(rec, self.secrets.get(secret_name(provider_id)))

    def for_task(self, task: str) -> tuple[dict, Provider]:
        if task not in TASKS:
            raise ValueError(f"Bilinmeyen görev: {task}")
        pid = self.routing().get(task)
        if not pid:
            raise ProviderNotConfigured(
                f"'{task}' görevi için yapay zeka sağlayıcısı atanmamış. "
                "Ayarlar > Sağlayıcılar bölümünden bir sağlayıcı ekleyip atayın.")
        model = self.routing_models().get(task)
        rec = self.get(pid)
        if model:
            rec = {**rec, "model": model}
        return rec, self.build(pid, model)

    async def test(self, provider_id: str) -> dict:
        provider = self.build(provider_id)
        try:
            out = await provider.generate("Kısa ve net cevap ver.", "Yalnızca OK yaz.",
                                          max_tokens=16)
        except ProviderError as exc:
            msg = redact(str(exc), [self.secrets.get(secret_name(provider_id))])
            self.set_status(provider_id, "error", msg)
            return {"ok": False, "error": msg}
        self.set_status(provider_id, "ok")
        return {"ok": True, "sample": str(out)[:40]}


def _factory(rec: dict, secret: str | None) -> Provider:
    cls = ADAPTERS.get((rec["type"], rec["mode"]))
    if not cls:
        raise ProviderNotConfigured("Desteklenmeyen sağlayıcı")
    return cls(secret=secret, model=rec.get("model"))


# Testler sahte bağdaştırıcı için bunu değiştirir.
build_provider: Callable[[dict, str | None], Provider] = _factory


def set_provider_factory(factory: Callable[[dict, str | None], Provider] | None) -> None:
    global build_provider
    build_provider = factory or _factory


_registry: ProviderRegistry | None = None


def get_registry() -> ProviderRegistry:
    global _registry
    if _registry is None:
        _registry = ProviderRegistry()
    return _registry


def set_registry(reg: ProviderRegistry | None) -> None:
    global _registry
    _registry = reg
