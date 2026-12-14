"""Sağlayıcı ortak arayüzü, hatalar ve JSON yardımcıları."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

TASKS = ("evaluate", "cv", "cover_letter", "answers", "outreach", "alerts", "enrich", "validate",
         "assistant")
# Atanmamış görev bu görevin sağlayıcısını kullanır.
TASK_FALLBACK = {"assistant": "evaluate"}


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


def local_when(dt: datetime, now: datetime | None = None) -> str:
    """"09:00" (bugün), "yarın 09:00", "15 Aralık 09:00" (Europe/Istanbul)."""
    loc = dt.astimezone(LOCAL_TZ)
    today = (now or datetime.now(timezone.utc)).astimezone(LOCAL_TZ).date()
    hhmm = loc.strftime("%H:%M")
    if loc.date() <= today:
        return hhmm
    if loc.date() == today + timedelta(days=1):
        return f"yarın {hhmm}"
    return f"{loc.day} {_TR_MONTHS[loc.month - 1]} {hhmm}"


class ProviderLimited(ProviderError):
    """Kullanım/hız sınırı doldu (bağlantı hatası değil). `resets_at` UTC, tz-aware."""

    def __init__(self, resets_at: datetime, provider_type: str | None = None):
        self.resets_at = resets_at
        self.provider_type = provider_type
        super().__init__(self.message("yeniden açılır"))

    def message(self, tail: str) -> str:
        return f"{vendor_genitive(self.provider_type)} kullanım sınırı doldu, {local_when(self.resets_at)}'da {tail}."


_MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_WEEKDAYS = {w: i for i, w in enumerate(["mon", "tue", "wed", "thu", "fri", "sat", "sun"])}
_TR_MONTHS = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
              "Eylül", "Ekim", "Kasım", "Aralık"]
_TIME = r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?"
_RESET_KW = re.compile(r"resets?\b", re.I)
_TZ_RE = re.compile(r"\(([^)]+)\)")
_REL_RE = re.compile(r"^\s*in\s+(?:about\s+|around\s+)?(\d+(?:\.\d+)?)\s*(minute|min|hour|hr|h|day|d|week|w)s?\b", re.I)
_ISO_RE = re.compile(r"^\s*(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?\s*(Z|[+-]\d{2}:?\d{2})?", re.I)
_MD_RE = re.compile(
    r"^\s*(?:on\s+)?(?:(?:mon|tue|wed|thu|fri|sat|sun)\w*,?\s+)?"
    r"(?:([a-z]{3})[a-z]*\.?\s+(\d{1,2})|(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]{3})[a-z]*\.?)"
    r"(?:st|nd|rd|th)?(?:,?\s*(\d{4}))?(?:\s*(?:,|at|·|-|@)?\s*" + _TIME + r")?", re.I)
_WD_RE = re.compile(r"^\s*(?:on\s+)?(mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,?\s*(?:at\s+|·\s*)?(?:" + _TIME + r")?", re.I)
_TOD_RE = re.compile(r"^\s*(?:at\s+)?" + _TIME, re.I)
_LIMIT_RE = re.compile(
    r"usage_limit_reached|rate_limit_error|rate_limit_exceeded|insufficient_quota|resource_exhausted|"
    r"hit your .{0,20}limit|usage limit|rate limit|quota exceeded|exceeded your current quota", re.I)
WEEKLY_DEFAULT = timedelta(hours=6)


def _hm(h: str | None, m: str | None, ap: str | None) -> tuple[int, int] | None:
    if h is None:
        return None
    hour, minute, ap = int(h), int(m or 0), (ap or "").lower()
    if ap == "pm" and hour < 12:
        hour += 12
    elif ap == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        raise ValueError("saat")
    return hour, minute


def _tz(name: str | None):
    if not name:
        return timezone.utc
    name = name.strip()
    if name.upper() in ("UTC", "GMT", "Z"):
        return timezone.utc
    try:
        return ZoneInfo(name)
    except Exception:  # noqa: BLE001
        return timezone.utc


def _parse_tail(tail: str, now: datetime) -> datetime | None:
    tzm = _TZ_RE.search(tail)
    tz = _tz(tzm.group(1) if tzm else None)
    local = now.astimezone(tz)
    if (m := _REL_RE.match(tail)):
        n, unit = float(m.group(1)), m.group(2).lower()
        delta = {"m": timedelta(minutes=n), "h": timedelta(hours=n), "d": timedelta(days=n),
                 "w": timedelta(weeks=n)}[unit[0] if unit[0] != "m" or unit == "min" or unit.startswith("minute") else "m"]
        return now + delta
    if (m := _ISO_RE.match(tail)):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh, mm, ss = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
        off = m.group(7)
        if off:
            if off.upper() == "Z":
                t = timezone.utc
            else:
                sign = -1 if off[0] == "-" else 1
                digits = off[1:].replace(":", "")
                t = timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:])))
        else:
            t = tz
        return datetime(y, mo, d, hh, mm, ss, tzinfo=t).astimezone(timezone.utc)
    if (m := _MD_RE.match(tail)):
        mon_s, day_s = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        mon = _MONTHS.get(mon_s.lower())
        if mon:
            day = int(day_s)
            hm = _hm(m.group(6), m.group(7), m.group(8)) or (0, 0)
            if m.group(5):
                return datetime(int(m.group(5)), mon, day, *hm, tzinfo=tz).astimezone(timezone.utc)
            for year in (local.year, local.year + 1, local.year + 2, local.year + 3, local.year + 4):
                try:
                    cand = datetime(year, mon, day, *hm, tzinfo=tz)
                except ValueError:  # 29 Şubat gibi
                    continue
                if cand > local:
                    return cand.astimezone(timezone.utc)
    if (m := _WD_RE.match(tail)):
        wd = _WEEKDAYS[m.group(1).lower()]
        hm = _hm(m.group(2), m.group(3), m.group(4)) or (0, 0)
        cand = local.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
        cand += timedelta(days=(wd - local.weekday()) % 7)
        if cand <= local:
            cand += timedelta(days=7)
        return cand.astimezone(timezone.utc)
    if (m := _TOD_RE.match(tail)):
        hm = _hm(m.group(1), m.group(2), m.group(3))
        if hm:
            cand = local.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)
            if cand <= local:
                cand += timedelta(days=1)
            return cand.astimezone(timezone.utc)
    return None


def parse_reset(text: str, now: datetime | None = None) -> datetime:
    """Sıfırlanma zamanı: "resets 10:30am (UTC)", "resets Dec 15, 9am (Europe/Istanbul)",
    "resets Mon 10:00", "resets in 3 days", "resets 2026-12-15T07:00:00Z".
    Bulunamazsa now + 1 saat; metinde "weekly" geçiyorsa now + 6 saat."""
    now = now or datetime.now(timezone.utc)
    text = text or ""
    for kw in _RESET_KW.finditer(text):
        try:
            got = _parse_tail(text[kw.end():kw.end() + 80], now)
        except (ValueError, OverflowError):
            got = None
        if got and got > now:
            return got
    if re.search(r"week", text, re.I):
        return now + WEEKLY_DEFAULT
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
