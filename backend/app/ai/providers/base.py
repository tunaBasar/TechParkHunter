"""Sağlayıcı ortak arayüzü, hatalar ve JSON yardımcıları."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

TASKS = ("evaluate", "cv", "cover_letter", "answers", "outreach", "alerts", "enrich", "validate")


class ProviderError(Exception):
    """Sağlayıcı çağrısı başarısız. Mesaj sır içermez (redact edilir)."""


class ProviderNotConfigured(ProviderError):
    """Görev için sağlayıcı atanmamış ya da sağlayıcı eksik."""


VENDOR = {"anthropic": ("Claude", "un"), "openai": ("ChatGPT", "nin"), "gemini": ("Gemini", "nin")}
LOCAL_TZ = ZoneInfo("Europe/Istanbul")


def vendor_name(ptype: str | None) -> str:
    return VENDOR.get(ptype or "", ("Yapay zeka", "nın"))[0]


def vendor_genitive(ptype: str | None) -> str:
    name, suf = VENDOR.get(ptype or "", ("Yapay zeka", "nın"))
    return f"{name}'{suf}"


def local_hhmm(dt: datetime) -> str:
    return dt.astimezone(LOCAL_TZ).strftime("%H:%M")


class ProviderLimited(ProviderError):
    """Kullanım/hız sınırı doldu (bağlantı hatası değil). `resets_at` UTC, tz-aware."""

    def __init__(self, resets_at: datetime, provider_type: str | None = None):
        self.resets_at = resets_at
        self.provider_type = provider_type
        super().__init__(self.message("yeniden açılır"))

    def message(self, tail: str) -> str:
        return f"{vendor_genitive(self.provider_type)} kullanım sınırı doldu, {local_hhmm(self.resets_at)}'da {tail}."


_RESET_RE = re.compile(
    r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:\(([^)]+)\))?", re.I)
_LIMIT_RE = re.compile(
    r"usage_limit_reached|rate_limit_error|rate_limit_exceeded|insufficient_quota|resource_exhausted|"
    r"hit your .{0,20}limit|usage limit|rate limit|quota exceeded|exceeded your current quota", re.I)


def parse_reset(text: str, now: datetime | None = None) -> datetime:
    """"resets 10:30am (UTC)" gibi metinden sıfırlanma zamanı; bulunamazsa now + 1 saat."""
    now = now or datetime.now(timezone.utc)
    m = _RESET_RE.search(text or "")
    if m:
        hour, minute, ap, tzname = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower(), m.group(4)
        try:
            if ap == "pm" and hour < 12:
                hour += 12
            elif ap == "am" and hour == 12:
                hour = 0
            tz = timezone.utc
            if tzname:
                try:
                    tz = ZoneInfo(tzname.strip()) if tzname.strip().upper() != "UTC" else timezone.utc
                except Exception:  # noqa: BLE001
                    tz = timezone.utc
            local = now.astimezone(tz)
            cand = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if cand <= local:
                cand += timedelta(days=1)
            return cand.astimezone(timezone.utc)
        except ValueError:
            pass
    return now + timedelta(hours=1)


def is_limit_text(text: str, status: int | None = None) -> bool:
    return status == 429 or bool(_LIMIT_RE.search(text or ""))


def limited_from(text: str, ptype: str | None, retry_after: float | None = None,
                 now: datetime | None = None) -> ProviderLimited:
    now = now or datetime.now(timezone.utc)
    if retry_after and retry_after > 0:
        return ProviderLimited(now + timedelta(seconds=retry_after), ptype)
    return ProviderLimited(parse_reset(text, now), ptype)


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
        except ProviderLimited as exc:
            exc.provider_type = exc.provider_type or self.type
            raise
        except ProviderError as exc:
            raise ProviderError(redact(str(exc), [self._secret])) from None
        except Exception as exc:  # SDK hataları: sırrı mesajdan temizle
            status = getattr(exc, "status_code", None)
            if status is None:
                status = getattr(exc, "code", None)
            text = f"{type(exc).__name__}: {exc}"
            if is_limit_text(text, status if isinstance(status, int) else None):
                retry = None
                try:
                    retry = float(exc.response.headers.get("retry-after"))  # type: ignore[attr-defined]
                except Exception:  # noqa: BLE001
                    pass
                raise limited_from(text, self.type, retry) from None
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
