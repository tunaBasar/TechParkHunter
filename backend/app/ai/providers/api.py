"""API anahtarlı bağdaştırıcılar: Anthropic, OpenAI, Gemini (google-genai)."""

from __future__ import annotations

from app.ai.providers import thinking as th
from app.ai.providers.base import Provider, ProviderError, schema_instruction


class AnthropicAPIProvider(Provider):
    type, mode = "anthropic", "api_key"
    default_model = "claude-sonnet-5-5"

    @property
    def thinking_supported(self) -> bool:
        return th.anthropic_effort(self.model or self.default_model, "medium") is not None

    async def _generate_text(self, system, prompt, schema, max_tokens):
        import anthropic

        client = anthropic.AsyncAnthropic(api_key=self._secret, timeout=self.timeout, max_retries=2)
        kwargs = dict(model=self.model or self.default_model, max_tokens=max_tokens,
                      system=system, messages=[{"role": "user", "content": prompt}])
        effort = th.anthropic_effort(kwargs["model"], self.thinking)
        if effort:
            kwargs["output_config"] = {"effort": effort}
        if schema:
            # Yapılandırılmış çıktı: tek bir aracı zorunlu kıl, girdisini al.
            kwargs["tools"] = [{"name": "output", "description": "Sonucu ver.",
                                "input_schema": schema}]
            kwargs["tool_choice"] = {"type": "tool", "name": "output"}
        msg = await client.messages.create(**kwargs)
        for block in msg.content:
            if schema and getattr(block, "type", "") == "tool_use":
                return dict(block.input)
        text = "".join(getattr(b, "text", "") for b in msg.content)
        if not text and not schema:
            raise ProviderError("Anthropic boş yanıt döndürdü")
        return text


class OpenAIAPIProvider(Provider):
    type, mode = "openai", "api_key"
    default_model = "gpt-6.2-sol"

    @property
    def thinking_supported(self) -> bool:
        return th.openai_effort(self.model or self.default_model, "medium") is not None

    async def _generate_text(self, system, prompt, schema, max_tokens):
        import openai

        client = openai.AsyncOpenAI(api_key=self._secret, timeout=self.timeout, max_retries=2)
        kwargs = dict(model=self.model or self.default_model,
                      max_completion_tokens=max_tokens,
                      messages=[{"role": "system", "content": system},
                                {"role": "user", "content": prompt + (schema_instruction(schema) if schema else "")}])
        effort = th.openai_effort(kwargs["model"], self.thinking)
        if effort:
            kwargs["reasoning_effort"] = effort
        if schema:
            kwargs["response_format"] = {"type": "json_object"}
        resp = await client.chat.completions.create(**kwargs)
        text = resp.choices[0].message.content or ""
        if not text:
            raise ProviderError("OpenAI boş yanıt döndürdü")
        return text


class GeminiAPIProvider(Provider):
    type, mode = "gemini", "api_key"
    default_model = "gemini-4-hydrogen"

    @property
    def thinking_supported(self) -> bool:
        return th.gemini_level(self.model or self.default_model, "medium") is not None

    async def _generate_text(self, system, prompt, schema, max_tokens):
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self._secret)
        config = types.GenerateContentConfig(system_instruction=system, max_output_tokens=max_tokens)
        level = th.gemini_level(self.model or self.default_model, self.thinking)
        if level:
            config.thinking_config = types.ThinkingConfig(
                thinking_level=types.ThinkingLevel[level])
        if schema:
            config.response_mime_type = "application/json"
            config.response_json_schema = schema
        resp = await client.aio.models.generate_content(
            model=self.model or self.default_model, contents=prompt, config=config)
        text = resp.text or ""
        if not text:
            raise ProviderError("Gemini boş yanıt döndürdü")
        return text
