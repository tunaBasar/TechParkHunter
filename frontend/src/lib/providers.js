export const PROVIDER_TYPES = {
  anthropic: { models: ['claude-sonnet-5-5', 'claude-opus-5-5', 'claude-haiku-5-5'], label: 'Claude (Anthropic)', cli: 'Abonelik: terminalde `claude setup-token` çalıştırıp çıkan token’ı yapıştır.', key: 'API anahtarı (console.anthropic.com)' },
  openai: { models: ['gpt-5-mini'], label: 'OpenAI', cli: 'Codex CLI girişi sunucuda yapılır; burada yalnızca modu seçersin.', key: 'API anahtarı (platform.openai.com)' },
  gemini: { models: ['gemini-2.5-flash', 'gemini-2.5-pro'], label: 'Gemini (Google)', cli: 'Gemini CLI girişi sunucuda yapılır; burada yalnızca modu seçersin.', key: 'AI Studio anahtarı (ücretsiz katman var)' },
};
