"""CLI bağdaştırıcıları: Claude Code (abonelik), Codex CLI, Gemini CLI.

Ortak güvenlik: boş geçici dizinde çalışır, araçlar kapalıdır, ortam yalnızca
PATH/HOME/dil ve gerekli token'ı içerir (sunucunun diğer sırları geçmez),
istem stdin'den verilir (süreç listesinde görünmez).

Bayraklar:
- claude: `claude --help` (2.1.x) çıktısından doğrulandı: -p, --output-format
  json, --tools "", --system-prompt, --json-schema, --no-session-persistence,
  --strict-mcp-config, --setting-sources. Abonelik token'ı
  `CLAUDE_CODE_OAUTH_TOKEN` (`claude setup-token` çıktısı).
- codex ve gemini bu makinede kurulu değil; bayraklar belgelere göre yazıldı,
  sunucuda `--help` ile doğrulanmalı:
  codex: `codex exec --skip-git-repo-check --sandbox read-only
  --output-last-message <dosya> [--output-schema <dosya>] -` (ChatGPT girişi
  `codex login` ile ~/.codex altında; isteğe bağlı sır CODEX_API_KEY).
  gemini: `gemini -p <istem> --output-format json` (JSON `response` alanı);
  giriş Google hesabıyla ~/.gemini altında ya da sır GEMINI_API_KEY.
- Düşünme seviyesi eşlemeleri ve kaynakları: `app/ai/providers/thinking.py`.
  claude `--effort` bayrağı `claude --help` ile doğrulandı.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

from app.ai.providers import thinking as th
from app.ai.providers.base import (Provider, ProviderError, is_limit_text, limited_from,
                                   schema_instruction)

_BASE_ENV_KEYS = ("PATH", "HOME", "LANG", "LC_ALL", "USER", "TMPDIR", "XDG_CONFIG_HOME",
                 "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "APPDATA", "LOCALAPPDATA",
                 "USERPROFILE", "TEMP", "TMP", "HOMEDRIVE", "HOMEPATH", "PROGRAMDATA")


def _clean_env(extra: dict[str, str]) -> dict[str, str]:
    env = {k: os.environ[k] for k in _BASE_ENV_KEYS if k in os.environ}
    env.update({k: v for k, v in extra.items() if v})
    return env


def _build_argv(found: str, args: list[str]) -> list[str]:
    """Windows'ta .cmd/.bat doğrudan çalışmaz: cmd /c ile sarılır (prompt stdin'den gider)."""
    if sys.platform == "win32" and found.lower().endswith((".cmd", ".bat")):
        return ["cmd", "/c", found, *args[1:]]
    return [found, *args[1:]] if sys.platform == "win32" else list(args)


async def run_cli(args: list[str], stdin: str, env: dict[str, str], cwd: str,
                  timeout: float) -> str:
    found = shutil.which(args[0], path=env.get("PATH"))
    if not found:
        raise ProviderError(f"'{args[0]}' komutu sunucuda bulunamadı")
    argv = _build_argv(found, args)
    proc = await asyncio.create_subprocess_exec(
        *argv, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE, env=env, cwd=cwd)
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin.encode()), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise ProviderError(f"'{args[0]}' zaman aşımına uğradı") from None
    except asyncio.CancelledError:  # kullanıcı durdurdu: alt süreç de sonlansın
        if proc.returncode is None:
            proc.kill()
        raise
    if proc.returncode != 0:
        full = ((err or b"") + b"\n" + (out or b"")).decode(errors="replace")
        ptype = {"claude": "anthropic", "codex": "openai", "gemini": "gemini"}.get(args[0])
        if is_limit_text(full):
            raise limited_from(full, ptype)
        tail = (err or out).decode(errors="replace").strip()[-400:]
        raise ProviderError(f"'{args[0]}' hata kodu {proc.returncode}: {tail}")
    return out.decode(errors="replace")


class ClaudeCLIProvider(Provider):
    type, mode = "anthropic", "cli"

    @property
    def thinking_supported(self) -> bool:
        return th.claude_cli_effort(self.model, "medium") is not None

    async def _generate_text(self, system, prompt, schema, max_tokens):
        if not self._secret:
            raise ProviderError("Claude abonelik token'ı yok (claude setup-token)")
        args = ["claude", "-p", "--output-format", "json", "--tools", "",
                "--system-prompt", system, "--no-session-persistence",
                "--strict-mcp-config", "--setting-sources", ""]
        if self.model:
            args += ["--model", self.model]
        effort = th.claude_cli_effort(self.model, self.thinking)
        if effort:
            args += ["--effort", effort]
        if schema:
            args += ["--json-schema", json.dumps(schema)]
        with tempfile.TemporaryDirectory() as cwd:
            raw = await run_cli(args, prompt, _clean_env({"CLAUDE_CODE_OAUTH_TOKEN": self._secret}),
                                cwd, self.timeout)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            raise ProviderError("claude JSON çıktı vermedi") from None
        if data.get("is_error"):
            blob = json.dumps(data, ensure_ascii=False)
            if is_limit_text(blob, data.get("api_error_status")):
                raise limited_from(str(data.get("result") or blob), "anthropic")
            raise ProviderError(f"claude hata döndürdü: {str(data.get('result'))[:300]}")
        if schema and isinstance(data.get("structured_output"), dict):
            return data["structured_output"]
        return data.get("result") or ""


class CodexCLIProvider(Provider):
    type, mode = "openai", "cli"

    @property
    def thinking_supported(self) -> bool:
        return th.openai_effort(self.model, "medium") is not None

    async def _generate_text(self, system, prompt, schema, max_tokens):
        with tempfile.TemporaryDirectory() as cwd:
            out_file = Path(cwd) / "last.txt"
            args = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only",
                    "--output-last-message", str(out_file)]
            if self.model:
                args += ["--model", self.model]
            effort = th.openai_effort(self.model, self.thinking)
            if effort:
                args += ["-c", f'model_reasoning_effort="{effort}"']
            if schema:
                schema_file = Path(cwd) / "schema.json"
                schema_file.write_text(json.dumps(schema))
                args += ["--output-schema", str(schema_file)]
            args.append("-")  # istem stdin'den
            full = f"{system}\n\n---\n\n{prompt}" + (schema_instruction(schema) if schema else "")
            env = _clean_env({"CODEX_API_KEY": self._secret or ""})
            stdout = await run_cli(args, full, env, cwd, self.timeout)
            return out_file.read_text(encoding="utf-8") if out_file.exists() else stdout


class GeminiCLIProvider(Provider):
    type, mode = "gemini", "cli"

    @property
    def thinking_supported(self) -> bool:
        return th.gemini_level(self.model, "medium") is not None

    async def _generate_text(self, system, prompt, schema, max_tokens):
        full = f"{system}\n\n---\n\n{prompt}" + (schema_instruction(schema) if schema else "")
        args = ["gemini", "--output-format", "json"]
        if self.model:
            args += ["--model", self.model]
        # İstem stdin'den gelir; -p boş bırakılınca stdin'e eklenir.
        args += ["-p", " "]
        extra = {"GEMINI_API_KEY": self._secret or ""}
        level = th.gemini_level(self.model, self.thinking)
        with tempfile.TemporaryDirectory() as cwd:
            if level:
                # Bayrak yok: modelConfigs geçersiz kılması geçici sistem ayar dosyasıyla verilir.
                settings = Path(cwd) / "gemini-settings.json"
                settings.write_text(json.dumps({"modelConfigs": {"overrides": [{
                    "match": {"model": self.model},
                    "modelConfig": {"generateContentConfig": {
                        "thinkingConfig": {"thinkingLevel": level}}}}]}}))
                extra["GEMINI_CLI_SYSTEM_SETTINGS_PATH"] = str(settings)
            raw = await run_cli(args, full, _clean_env(extra), cwd, self.timeout)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return raw
        if data.get("error"):
            if is_limit_text(json.dumps(data["error"], ensure_ascii=False)):
                raise limited_from(json.dumps(data["error"], ensure_ascii=False), "gemini")
            raise ProviderError(f"gemini hata döndürdü: {str(data['error'])[:300]}")
        return data.get("response") or ""
