"""Sağlayıcı ortak arayüzü, hatalar ve JSON yardımcıları."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

TASKS = ("evaluate", "cv", "cover_letter", "answers", "outreach", "alerts", "enrich", "validate")


class ProviderError(Exception):
    """Sağlayıcı çağrısı başarısız. Mesaj sır içermez (redact edilir)."""


class ProviderNotConfigured(ProviderError):
    """Görev için sağlayıcı atanmamış ya da sağlayıcı eksik."""


def redact(text: str, secrets: list[str | None]) -> str:
    out = str(text)
    for s in secrets:
        if s and len(s) >= 4:
            out = out.replace(s, "[GİZLİ]")
    return out


class Provider(ABC):
    """Tüm bağdaştırıcıların ortak arayüzü.

    `generate` şema verilirse dict, verilmezse str döner. Sağlayıcılar araç
    kullanmaz; yalnızca metin üretir.
    """

    type: str = ""
    mode: str = ""

    def __init__(self, secret: str | None = None, model: str | None = None, timeout: float = 180,
                 thinking: str | None = None):
        self._secret = secret
        self.model = model
        self.timeout = timeout
        self.thinking = thinking  # off/low/medium/high ya da None (sağlayıcı varsayılanı)

    @property
    def thinking_supported(self) -> bool:
        """Seçili model için `thinking` seviyesi sağlayıcıya iletilebiliyor mu?"""
        return False

    @abstractmethod
    async def _generate_text(self, system: str, prompt: str, schema: dict | None,
                             max_tokens: int) -> str | dict:
        ...

    async def generate(self, system: str, prompt: str, schema: dict | None = None,
                       max_tokens: int = 2048) -> str | dict:
        try:
            out = await self._generate_text(system, prompt, schema, max_tokens)
        except ProviderError as exc:
            raise ProviderError(redact(str(exc), [self._secret])) from None
        except Exception as exc:  # SDK hataları: sırrı mesajdan temizle
            raise ProviderError(redact(f"{type(exc).__name__}: {exc}", [self._secret])) from None
        if schema is None:
            return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        data = out if isinstance(out, dict) else parse_json(out)
        validate_schema(data, schema)
        return data


def schema_instruction(schema: dict) -> str:
    return ("\n\nYanıtı YALNIZCA şu JSON şemasına uyan tek bir JSON nesnesi olarak ver, "
            "başka metin ekleme:\n" + json.dumps(schema, ensure_ascii=False))


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def parse_json(text: str) -> dict:
    text = (text or "").strip()
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ProviderError("Sağlayıcı geçerli JSON döndürmedi") from None
        try:
            data = json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            raise ProviderError("Sağlayıcı geçerli JSON döndürmedi") from None
    if not isinstance(data, dict):
        raise ProviderError("Sağlayıcı JSON nesnesi döndürmedi")
    return data


_TYPES = {"object": dict, "array": list, "string": str, "integer": int,
          "number": (int, float), "boolean": bool}


def validate_schema(data: Any, schema: dict, path: str = "$") -> None:
    """Küçük JSON şema denetimi: type, required, properties, items, enum."""
    t = schema.get("type")
    if t:
        types = t if isinstance(t, list) else [t]
        ok = any(isinstance(data, _TYPES[x]) and not (x in ("integer", "number") and isinstance(data, bool))
                 for x in types if x in _TYPES) or ("null" in types and data is None)
        if not ok:
            raise ProviderError(f"Yanıt şemaya uymuyor: {path} {t} olmalı")
    if "enum" in schema and data not in schema["enum"]:
        raise ProviderError(f"Yanıt şemaya uymuyor: {path} izinli değerlerden biri değil")
    if isinstance(data, dict):
        for key in schema.get("required", []):
            if key not in data:
                raise ProviderError(f"Yanıt şemaya uymuyor: {path}.{key} eksik")
        for key, sub in schema.get("properties", {}).items():
            if key in data:
                validate_schema(data[key], sub, f"{path}.{key}")
    if isinstance(data, list) and "items" in schema:
        for i, item in enumerate(data):
            validate_schema(item, schema["items"], f"{path}[{i}]")
