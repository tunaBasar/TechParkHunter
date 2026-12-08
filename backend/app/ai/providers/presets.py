"""Önerilen görev -> model dağılımı (tek veri yapısı).

Kalite görevleri en güçlü, orta görevler dengeli, hacim görevi en hızlı/ucuz modeli alır.
Kaynaklar (2026-12-08'de doğrulandı):
- anthropic api_key: https://platform.claude.com/docs/en/models/overview
  (claude-opus-5-5 / claude-sonnet-5-5 / claude-haiku-5-5; claude-fable-5-2 daha üstte
  ama pahalı/özel olduğundan kalite katmanı için seçilmedi).
- anthropic cli: Claude Code `--model` takma adları; `claude --help` "opus" ve "sonnet"
  takma adlarını sayar, "haiku" yazmaz, bu yüzden hacim için tam ad kullanılır.
  Kaynak: https://code.claude.com/docs/en/model-config
- openai (api ve codex cli): https://developers.openai.com/api/docs/models
  (gpt-6.2-astra amiral, gpt-6.2-sol dengeli, gpt-6-luna yüksek hacim).
  Codex CLI bayrağı `-m/--model`: https://developers.openai.com/codex/cli
- gemini (api ve cli): https://aistudio.google.com/docs/latest-model
  (gemini-4-hydrogen genel, gemini-3.5-flash-lite hacim). Kalite katmanı da bilerek
  hydrogen: kullanıcı büyük olasılıkla AI Studio ÜCRETSİZ anahtarı kullanır ve gemini-4-carbon
  ücretli hesap ister; carbon preset'i CV/ön yazıyı kırardı. Ücretli hesapta kullanıcı görev
  modelini elle `gemini-4-carbon` yapabilir (PUT /api/ai/routing "models").
  Gemini CLI bayrağı `-m/--model`: https://github.com/google-gemini/gemini-cli
"""

from __future__ import annotations

QUALITY, BALANCED, VOLUME = "quality", "balanced", "volume"

TASK_TIER = {
    "cv": QUALITY, "cover_letter": QUALITY,
    "evaluate": BALANCED, "answers": BALANCED, "outreach": BALANCED,
    "validate": BALANCED, "enrich": BALANCED,
    "alerts": VOLUME,
}

# (type, mode) -> {katman: model}
PRESET_MODELS: dict[tuple[str, str], dict[str, str]] = {
    ("anthropic", "api_key"): {QUALITY: "claude-opus-5-5", BALANCED: "claude-sonnet-5-5",
                               VOLUME: "claude-haiku-5-5"},
    ("anthropic", "cli"): {QUALITY: "opus", BALANCED: "sonnet", VOLUME: "claude-haiku-5-5"},
    ("openai", "api_key"): {QUALITY: "gpt-6.2-astra", BALANCED: "gpt-6.2-sol",
                            VOLUME: "gpt-6-luna"},
    ("openai", "cli"): {QUALITY: "gpt-6.2-astra", BALANCED: "gpt-6.2-sol", VOLUME: "gpt-6-luna"},
    ("gemini", "api_key"): {QUALITY: "gemini-4-hydrogen", BALANCED: "gemini-4-hydrogen",
                            VOLUME: "gemini-3.5-flash-lite"},
    ("gemini", "cli"): {QUALITY: "gemini-4-hydrogen", BALANCED: "gemini-4-hydrogen",
                        VOLUME: "gemini-3.5-flash-lite"},
}


def preset_model(type: str, mode: str, task: str) -> str | None:
    table = PRESET_MODELS.get((type, mode))
    tier = TASK_TIER.get(task)
    return table.get(tier) if table and tier else None
