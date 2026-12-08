"""Düşünme (thinking) seviyesini sağlayıcı parametresine çeviren saf işlevler.

Seviyeler: off, low, medium, high. Her işlev desteklenmeyen model/seviye için None döner,
çağıran taraf parametreyi hiç eklemez (hata verilmez). Eşlemeler resmi belgeden doğrulandı
(2026-12-08):

- Anthropic API: `output_config={"effort": ...}` (low/medium/high/xhigh/max). Effort `thinking`
  nesnesinin içine konmaz. Düşünme türü (adaptive) 5.5 modellerinde zaten varsayılandır ve
  yapılandırılmış çıktıdaki zorunlu araç seçimiyle çakışmaması için `thinking` gönderilmez;
  belge: effort düşünmeyle de düşünmesiz de çalışır. Kapatma yok: Claude Code belgesi
  Opus/Sonnet/Haiku 5.5'te düşünmenin kapatılamadığını, azaltmak için effort düşürmeyi söyler,
  bu yüzden off = low.
  https://platform.claude.com/docs/en/build-with-claude/effort
  https://platform.claude.com/docs/en/build-with-claude/adaptive-thinking
  https://code.claude.com/docs/en/model-config  (bölüm: "Where you can't turn thinking off")
- Claude Code CLI: `--effort <low|medium|high|xhigh|max>` (`claude --help` 2.1.x ile doğrulandı).
  `MAX_THINKING_TOKENS=0` 5.5 modellerinde etkisizdir, bu yüzden off = `--effort low`.
  https://code.claude.com/docs/en/model-config
- OpenAI API: Chat Completions `reasoning_effort`. GPT-6.2 Astra ve Sol `none` değerini 400 ile
  reddeder, belge "none ya da minimal kullanıyorsan low kullan" der: off = low.
  https://developers.openai.com/api/docs/guides/reasoning
  https://developers.openai.com/api/docs/guides/latest-model
- Codex CLI: `-c model_reasoning_effort="<seviye>"` (config.toml anahtarı, -c ile geçersiz kılınır).
  https://developers.openai.com/codex/config-reference
- Gemini API: `ThinkingConfig(thinking_level=...)`. gemini-4-* low/medium/high(/xhigh) destekler,
  minimal yoktur ve parametre Gemini 4 için zorunludur: off = LOW. gemini-3.5-flash-lite
  minimal/low/medium/high destekler: off = MINIMAL.
  https://ai.google.dev/gemini-api/docs/thinking
- Gemini CLI: ayrı bayrak yok. settings.json `modelConfigs.overrides[].modelConfig.
  generateContentConfig.thinkingConfig.thinkingLevel` ("HIGH" gibi büyük harf) belgelenmiştir.
  Geçici bir sistem ayar dosyasıyla (GEMINI_CLI_SYSTEM_SETTINGS_PATH) verilir. Bu makinede gemini
  kurulu olmadığından sunucuda ayrıca denenmelidir.
  https://github.com/google-gemini/gemini-cli/blob/main/docs/reference/configuration.md
"""

from __future__ import annotations

import re

LEVELS = ("off", "low", "medium", "high")
_BASIC = {"low": "low", "medium": "medium", "high": "high"}


def valid_level(level) -> bool:
    return isinstance(level, str) and level in LEVELS


def _norm(level: str | None) -> str | None:
    return level if valid_level(level) else None


def _version(model: str, pattern: str):
    m = re.match(pattern, model or "")
    if not m:
        return None
    return tuple(int(x) for x in m.groups() if x is not None)


def anthropic_effort(model: str | None, level: str | None) -> str | None:
    """Anthropic API `output_config.effort` değeri ya da None (desteklenmiyor)."""
    level = _norm(level)
    model = model or ""
    if not level:
        return None
    m = re.match(r"^claude-(opus|sonnet|haiku|fable|mythos)-(\d+)(?:-(\d+))?", model)
    if not m:
        return None
    family, major, minor = m.group(1), int(m.group(2)), int(m.group(3) or 0)
    ok = major >= 5 or (major == 4 and minor >= 6 and family != "haiku")
    return ("low" if level == "off" else level) if ok else None


def claude_cli_effort(model: str | None, level: str | None) -> str | None:
    """`claude --effort` değeri. Takma adlar (opus, sonnet) ve claude-* adları desteklenir."""
    level = _norm(level)
    model = model or ""
    if not level:
        return None
    if model and model not in ("opus", "sonnet", "haiku") and not model.startswith("claude-"):
        return None
    return "low" if level == "off" else level


def openai_effort(model: str | None, level: str | None) -> str | None:
    """OpenAI `reasoning_effort` (API) ve Codex `model_reasoning_effort` değeri."""
    level = _norm(level)
    if not level or not (model or "").startswith(("gpt-6", "gpt-5")):
        return None
    return "low" if level == "off" else level


_GEMINI_MINIMAL = {"gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.6-flash",
                   "gemini-3-flash-preview", "gemini-3.1-flash-lite"}


def gemini_level(model: str | None, level: str | None) -> str | None:
    """Gemini `thinking_level` adı (LOW/MEDIUM/HIGH/MINIMAL) ya da None."""
    level = _norm(level)
    model = model or ""
    if not level:
        return None
    v = _version(model, r"^gemini-(\d+)(?:\.(\d+))?-")
    if not v or v[0] < 3:
        return None
    if level == "off":
        return "MINIMAL" if model in _GEMINI_MINIMAL else "LOW"
    return _BASIC[level].upper()
