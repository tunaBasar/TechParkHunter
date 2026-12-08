export const PROVIDER_TYPES: Record<string, { label: string; models: string[]; cli: string; key: string }> = {
  anthropic: { label: 'Claude (Anthropic)', models: ['claude-sonnet-5-5', 'claude-opus-5-5', 'claude-haiku-5-5'], cli: 'Abonelik: terminalde `claude setup-token` çalıştırıp çıkan token’ı yapıştır.', key: 'API anahtarı (console.anthropic.com)' },
  openai: { label: 'OpenAI', models: ['gpt-5-mini'], cli: 'Codex CLI girişi sunucuda yapılır; burada yalnızca modu seçersin.', key: 'API anahtarı (platform.openai.com)' },
  gemini: { label: 'Gemini (Google)', models: ['gemini-2.5-flash', 'gemini-2.5-pro'], cli: 'Gemini CLI girişi sunucuda yapılır; burada yalnızca modu seçersin.', key: 'AI Studio anahtarı (ücretsiz katman var)' },
};

/** Görev bazlı atama anahtarları (backend ai/providers/registry.py TASKS). */
export const TASKS: [string, string, string][] = [
  ['evaluate', 'İlan değerlendirme', 'Puan, gerekçe ve karar'],
  ['cv', 'CV', 'İlana özel tek sayfa CV'],
  ['cover_letter', 'Cover letter', 'Ön yazı'],
  ['answers', 'Form cevapları', 'Başvuru formu soruları'],
  ['outreach', 'Outreach', 'İK mail ve davet taslakları'],
  ['alerts', 'Alarm kurulumu', 'İş alarmı önerileri'],
  ['validate', 'Doğrulama', 'Üretilen metni Hayat Belgesiyle karşılaştırır'],
  ['enrich', 'Zenginleştirme', 'Hayat Belgesi link önerileri'],
];
