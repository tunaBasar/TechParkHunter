"""Testler için sahte bağdaştırıcı: gerçek sağlayıcı çağırmaz."""

from __future__ import annotations

from typing import Any, Callable

from app.ai.providers.base import Provider


class FakeProvider(Provider):
    type, mode = "fake", "fake"

    def __init__(self, responder: Callable[[str, str, dict | None], Any] | Any = "OK", **kw):
        super().__init__(**kw)
        self.responder = responder
        self.calls: list[dict] = []

    async def _generate_text(self, system, prompt, schema, max_tokens):
        self.calls.append({"system": system, "prompt": prompt, "schema": schema})
        if callable(self.responder):
            return self.responder(system, prompt, schema)
        return self.responder
