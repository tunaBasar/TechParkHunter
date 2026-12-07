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
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
from pathlib import Path

from app.ai.providers.base import Provider, ProviderError, schema_instruction

_BASE_ENV_KEYS = ("PATH", "HOME", "LANG", "LC_ALL", "USER", "TMPDIR", "XDG_CONFIG_HOME")


def _clean_env(extra: dict[str, str]) -> dict[str, str]:
    env = {k: os.environ[k] for k in _BASE_ENV_KEYS if k in os.environ}
    env.update({k: v for k, v in extra.items() if v})
    return env


async def run_cli(args: list[str], stdin: str, env: dict[str, str], cwd: str,
                  timeout: float) -> str:
    if not shutil.which(args[0], path=env.get("PATH")):
        raise ProviderError(f"'{args[0]}' komutu sunucuda bulunamadı")
    proc = await asyncio.create_subprocess_exec(
        *args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE, env=env, cwd=cwd)
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin.encode()), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        raise ProviderError(f"'{args[0]}' zaman aşımına uğradı") from None
    if proc.returncode != 0:
        tail = (err or out).decode(errors="replace").strip()[-400:]
        raise ProviderError(f"'{args[0]}' hata kodu {proc.returncode}: {tail}")
    return out.decode(errors="replace")


class ClaudeCLIProvider(Provider):
    type, mode = "anthropic", "cli"

    async def _generate_text(self, system, prompt, schema, max_tokens):
        if not self._secret:
            raise ProviderError("Claude abonelik token'ı yok (claude setup-token)")
        args = ["claude", "-p", "--output-format", "json", "--tools", "",
                "--system-prompt", system, "--no-session-persistence",
                "--strict-mcp-config", "--setting-sources", ""]
        if self.model:
            args += ["--model", self.model]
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
            raise ProviderError(f"claude hata döndürdü: {str(data.get('result'))[:300]}")
        if schema and isinstance(data.get("structured_output"), dict):
            return data["structured_output"]
        return data.get("result") or ""


class CodexCLIProvider(Provider):
    type, mode = "openai", "cli"

    async def _generate_text(self, system, prompt, schema, max_tokens):
        with tempfile.TemporaryDirectory() as cwd:
            out_file = Path(cwd) / "last.txt"
            args = ["codex", "exec", "--skip-git-repo-check", "--sandbox", "read-only",
                    "--output-last-message", str(out_file)]
            if self.model:
                args += ["--model", self.model]
            if schema:
                schema_file = Path(cwd) / "schema.json"
                schema_file.write_text(json.dumps(schema))
                args += ["--output-schema", str(schema_file)]
            args.append("-")  # istem stdin'den
            full = f"{system}\n\n---\n\n{prompt}" + (schema_instruction(schema) if schema else "")
            env = _clean_env({"CODEX_API_KEY": self._secret or ""})
            stdout = await run_cli(args, full, env, cwd, self.timeout)
            return out_file.read_text() if out_file.exists() else stdout


class GeminiCLIProvider(Provider):
    type, mode = "gemini", "cli"

    async def _generate_text(self, system, prompt, schema, max_tokens):
        full = f"{system}\n\n---\n\n{prompt}" + (schema_instruction(schema) if schema else "")
        args = ["gemini", "--output-format", "json"]
        if self.model:
            args += ["--model", self.model]
        # İstem stdin'den gelir; -p boş bırakılınca stdin'e eklenir.
        args += ["-p", " "]
        with tempfile.TemporaryDirectory() as cwd:
            raw = await run_cli(args, full, _clean_env({"GEMINI_API_KEY": self._secret or ""}),
                                cwd, self.timeout)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return raw
        if data.get("error"):
            raise ProviderError(f"gemini hata döndürdü: {str(data['error'])[:300]}")
        return data.get("response") or ""
