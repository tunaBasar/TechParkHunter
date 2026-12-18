import * as S from '@/api/schemas';
import { atsOf, evalOf, isTime } from '@/lib/format';
import { safeName } from '@/lib/cvCache';
import { NUM, buildSettingsPayload, checkSchedule } from '@/screens/Settings';

// Örnekler GERÇEK backend biçiminden (backend/app/**, ~/.jcode/scratch/ui_real/get_shapes.json).
test('Settings gerçek yanıtı', () => {
  const r = S.Settings.parse({ ai_eval_threshold: 40, outreach_threshold: 70, daily_invite_limit: 10, daily_email_limit: 10, cv_retention_days: 30, collect_times: ['08:30'], phone_cv_cache: 10, live_idle_minutes: 15 });
  expect(r.collect_times).toEqual(['08:30']);
});

test('Provider: last_error null -> boş metin', () => {
  const p = S.Provider.parse({ id: 'x', type: 'openai', mode: 'api_key', label: 'L', model: null, status: 'untested', last_error: null, has_secret: true, created_at: 't' });
  expect(p.last_error).toBe('');
  expect(p.model).toBe('');
});

test('Queue öğesi: without_note 0/1 ve warnings', () => {
  const q = S.QueueItem.parse({ id: 1, type: 'email', status: 'draft', without_note: 0, warnings: [], updated_at: null, to: 'a@b.c' });
  expect(q.without_note).toBe(false);
  expect(q.subject).toBe('');
});

test('Packet: JSON kolonları ve rewrites', () => {
  const p = S.Packet.parse({ id: 'p', job_id: 'j', status: 'ready', answers: [{ key: 'k', question: 'Q', answer: 'A', source: 'profile' }], removed: [{ section: 's', text: 't', reasons: ['r'] }], rewrites: [{ kind: 'rewrite', section: 's', from: 'a', to: 'b', reasons: [] }], warnings: [], edit_warnings: [], company_duplicate: ['X'], user_edited: 0, applied_at: null, cv: {}, cv_info: {} });
  expect(p.rewrites[0].to).toBe('b');
  expect(p.user_edited).toBe(false);
  expect(p.applied_at).toBe('');
});

test('Packet: eksik status reddedilir', () => {
  expect(S.Packet.safeParse({ id: 'p', job_id: 'j' }).success).toBe(false);
});

test('Applications: gerçek alanlar (company, position, channel, status, applied_at)', () => {
  const a = S.Applications.parse([{ id: 1, company: 'C', position: 'P', channel: 'linkedin', location: '', applied_at: '2026-01-01', status: 'gönderildi', notes: '', source_ref: 'r', cv_path: '' }]);
  expect(a[0].position).toBe('P');
});

test('Jobs listesi ve kaynaklar nesne sarmalı', () => {
  expect(S.JobList.parse({ jobs: [{ id: 'j', title: 'T', ats: { score: 1 }, ai_eval: {} }], total: 1 }).total).toBe(1);
  expect(S.SourcesResp.parse({ sources: [{ id: 'linkedin', type: 'linkedin', name: 'LinkedIn', enabled: true, needs_browser: true, session: 'none' }], title_keywords: [] }).sources).toHaveLength(1);
  expect(S.Alerts.parse({ alerts: [{ id: 1, site: 's', query: 'q', status: 'proposed' }] }).alerts[0].location).toBe('');
});

test('QueueProgress: linkedin_pause null', () => {
  const p = S.QueueProgress.parse({ sent: 0, total: 0, queued: 0, running: false, limits: { email: { limit: 10, sent: 0, remaining: 10 } }, linkedin_pause: null, note_quota_exhausted: false, login_wall: false });
  expect(p.limits.email.remaining).toBe(10);
});

test('atsOf: liste (özet) ve detay (ham tailored) biçimi', () => {
  expect(atsOf({ ats: { score: 70, signals: ['x'], matched: ['Python'], missing: ['Go'] }, ats_score: null })).toMatchObject({ score: 70, signals: ['x'], matched: ['Python'], missing: ['Go'] });
  expect(atsOf({ ats: { tailored: { score: 55, signals: ['y'], matched_labels: ['A'], missing_entirely_labels: ['B'] } }, ats_score: 55 })).toMatchObject({ score: 55, signals: ['y'], matched: ['A'], missing: ['B'] });
});

test('evalOf: eski Türkçe anahtarlar', () => {
  expect(evalOf({ ai_eval: { puan: 61.4, karar: 'maybe', gerekce: 'g' } })).toMatchObject({ score: 61, decision: 'maybe', reason: 'g' });
  expect(evalOf({ ai_eval: {} }).decision).toBeNull();
});

test('paket dosya adı temizlenir', () => {
  expect(safeName('CV - Acme/Ltd - Dev: "Jr"', 'pdf')).toBe('CV - Acme Ltd - Dev Jr.pdf');
  expect(safeName('  ', 'txt')).toBe('dosya.txt');
});

test('Ayarlar: arka ucun bugünkü yanıtı ayrıştırılır (kaldırılan alanlar zorunlu değil)', () => {
  // GET /api/settings gerçek yanıtının biçimi (değerler sahte).
  const live = {
    ai_eval_threshold: 40, outreach_threshold: 70, daily_invite_limit: 10, daily_email_limit: 10, cv_retention_days: 30,
    collect_times: ['08:30'], search_schedule: { enabled: false, times: ['09:00'] },
    campaign_settings: { cities_office: ['Ankara'], allow_remote: true, sector_filter: true, extra_keywords: [] },
    search_plan: { keywords: [] }, humanize_prompt: 'Kısa yaz.', site_last_collect: {},
  };
  const r = S.Settings.safeParse(live);
  expect(r.success).toBe(true);
  expect(S.Settings.safeParse({ ...live, campaign_settings: undefined }).success).toBe(true);
});

test('Ayar formu doğrulaması', () => {
  const form = { ai_eval_threshold: '40', outreach_threshold: '70', daily_invite_limit: '10', daily_email_limit: '10', cv_retention_days: '30', phone_cv_cache: '10' };
  expect(buildSettingsPayload(form).payload?.ai_eval_threshold).toBe(40);
  expect(buildSettingsPayload({ ...form, cv_retention_days: '0' }).errors.cv_retention_days).toBeTruthy();
  // Günlük mail sınırını kullanıcı belirler: 0-500.
  expect(buildSettingsPayload({ ...form, daily_email_limit: '250' }).payload?.daily_email_limit).toBe(250);
  expect(buildSettingsPayload({ ...form, daily_email_limit: '501' }).errors.daily_email_limit).toBeTruthy();
  expect(isTime('23:59')).toBe(true);
});

test('otomatik CV satırı kalktı: form ve gövdede auto_packet_daily_limit yok', () => {
  expect(NUM.map(([k]) => k as string)).not.toContain('auto_packet_daily_limit');
  expect(NUM.some(([, label]) => /CV hazırlansın/.test(label))).toBe(false);
  const form = { ai_eval_threshold: '40', outreach_threshold: '70', daily_invite_limit: '10', daily_email_limit: '10', cv_retention_days: '30', phone_cv_cache: '10', auto_packet_daily_limit: '5' };
  const p = buildSettingsPayload(form as never).payload ?? {};
  expect('auto_packet_daily_limit' in p).toBe(false);
  expect('collect_times' in p).toBe(false);
});

test('zamanlanmış arama: SS:DD, tekrarsız, sıralı, en çok 3', () => {
  expect(checkSchedule(['19:30', '09:00', '09:00']).times).toEqual(['09:00', '19:30']);
  expect(checkSchedule(['9:00']).error).toBeTruthy();
  expect(checkSchedule(['24:00']).error).toBeTruthy();
  expect(checkSchedule(['08:00', '12:00', '18:00']).times).toHaveLength(3);
  expect(checkSchedule(['08:00', '12:00', '18:00', '21:00']).error).toMatch(/En çok 3/);
  expect(checkSchedule([]).times).toEqual([]);
});

test('Ayarlar: search_schedule okunur, auto_packet atılır', () => {
  const base = { ai_eval_threshold: 1, outreach_threshold: 1, daily_invite_limit: 1, daily_email_limit: 1, cv_retention_days: 1, collect_times: [], phone_cv_cache: 1 };
  const s = S.Settings.parse({ ...base, search_schedule: { enabled: false, times: ['09:00'] } });
  expect(s.search_schedule).toEqual({ enabled: false, times: ['09:00'] });
  expect(S.Settings.parse(base).search_schedule).toBeUndefined();
});

test('Routing: görev anahtarları + models (yeni biçim) ve eski biçim', () => {
  const r = S.Routing.parse({ evaluate: null, cv: 'a1', cover_letter: null, answers: null, outreach: null, alerts: 'a1', enrich: null, validate: null, models: { cv: 'opus', alerts: null } });
  expect(r.cv).toBe('a1');
  expect(r.models?.cv).toBe('opus');
  expect(S.Routing.parse({ evaluate: 'x' }).cv).toBeNull();
  expect(S.Routing.safeParse({ evaluate: 5 }).success).toBe(false);
});

test('Recommendations + thinking', () => {
  const rec = S.Recommendations.parse({ checked_at: '2026-12-08', thinking_levels: ['off', 'low', 'medium', 'high'], providers: [{ type: 'anthropic', mode: 'cli', label: 'Claude', note: 'n', sources: ['https://x'], tasks: { cv: { model: 'opus', thinking: 'high', reason: 'r' } } }] });
  expect(rec.providers[0].tasks.cv.thinking).toBe('high');
  expect(S.Routing.parse({ cv: 'a', thinking: { cv: 'high' } }).thinking?.cv).toBe('high');
});

test('Faz B: Settings Easy Apply alanları isteğe bağlı', () => {
  const base = { ai_eval_threshold: 1, outreach_threshold: 1, daily_invite_limit: 1, daily_email_limit: 1, cv_retention_days: 1, collect_times: [], phone_cv_cache: 1 };
  expect(S.Settings.parse(base).easy_apply_enabled).toBeUndefined();
  const r = S.Settings.parse({ ...base, easy_apply_enabled: true, easy_apply_daily_limit: 10, easy_apply_min_interval_sec: 180, easy_apply_remaining_today: 7 });
  expect(r.easy_apply_remaining_today).toBe(7);
});

test('Faz B: SiteStatus needs_reconnect ve rate_limited', () => {
  const a = S.SiteStatus.parse({ site: 'linkedin', cookies_present: true, last_check: { at: 't', logged_in: null, reason: 'rate_limited' } });
  expect(a.needs_reconnect).toBe(false);
  expect(S.SiteStatus.parse({ site: 'x', cookies_present: true, needs_reconnect: true, last_check: null }).needs_reconnect).toBe(true);
  expect(S.SiteCheck.parse({ site: 'x', logged_in: null, reason: 'rate_limited', cached: true }).cached).toBe(true);
});

test('Activity bilinmeyen kind satırını atlar, eksik alanlarda çökmez', () => {
  const a = S.Activity.parse({ date: '2026-12-09', provider: null, evaluated: 9, items: [
    { kind: 'evaluated', text: 'Claude 9 ilanı değerlendirdi', at: 'x' },
    { kind: 'uzaylı', text: 'bilinmez', at: 'x' },
    { kind: 'packet_ready', job_id: 5, text: 'CV hazır', at: 'x' },
    'bozuk',
  ] });
  expect(a.items.map((i) => i.kind)).toEqual(['evaluated', 'packet_ready']);
  expect(a.items[1].job_id).toBe('5');
  expect(a.provider ?? null).toBeNull();
  expect(a.recommended).toBeNull();
});

test('AiEval v2 alanları isteğe bağlı, eski kayıt geçerli', () => {
  expect(S.AiEval.parse({ score: 70, decision: 'apply' }).breakdown).toBeUndefined();
  const v = S.AiEval.parse({ score: 62, score_version: 2, base: 50, breakdown: [{ points: 12, kind: 'skill', text: 'Java' }], notes: ['Ankara'], by: 'ai', profile_conflict: 'preference' });
  expect(v.profile_conflict).toBe('preference');
  expect(v.breakdown?.[0].points).toBe(12);
  expect(S.EvalStats.parse({ outdated_evals: 14, evaluated: 20, unevaluated: 3 }).outdated_evals).toBe(14);
  expect(S.EvaluateOutdated.parse({ skipped: 'meşgul', evaluated: 0, remaining_outdated: 14 }).skipped).toBe('meşgul');
});

test('atsOf: yeni alanlar ve eski sunucu', () => {
  const a = atsOf({ ats: { base: { score: 54 }, potential: { score: 71, addable_labels: ['Kafka'] }, packet: { score: 70, added_labels: ['Kafka'], still_missing: ['AWS'], ai_calls: 2 } }, ats_score: 70 });
  expect(a).toMatchObject({ baseScore: 54, potentialScore: 71, addable: ['Kafka'], packetScore: 70, packetAdded: ['Kafka'], stillMissing: ['AWS'], aiCalls: 2 });
  expect(atsOf({ ats: { tailored: { score: 55 } }, ats_score: 55 })).toMatchObject({ baseScore: null, potentialScore: null, packetScore: null, score: 55 });
});

test('HumanizeResult ve ayarlar', () => {
  const r = S.HumanizeResult.parse({ ok: true, id: 1, body: 'Merhaba', original: 'Selam', subject: 'K', fixes: ['madde işareti'], dropped: [{ metin: 'X', neden: ['yeni bilgi'] }], warnings: ['firma'] });
  expect(r.dropped[0].neden).toEqual(['yeni bilgi']);
  expect(S.HumanizeResult.parse({ ok: true, body: 'a', original: 'b' })).toMatchObject({ fixes: [], dropped: [], warnings: [] });
  expect(S.HumanizeSettings.parse({ prompt: 'p', default_prompt: 'd', custom: false })).toMatchObject({ auto: false, custom: false });
  expect(S.QueueItem.parse({ id: 1, type: 'email', status: 'draft' })).toMatchObject({ can_revert: false, humanized_at: null });
});

test('QueueProgress: email_retry ve yeni alanlar, eski biçim de parse edilir', () => {
  const base = { sent: 0, total: 2, queued: 2, running: true, limits: {}, note_quota_exhausted: false, login_wall: false };
  const old = S.QueueProgress.parse(base);
  expect(old.email_retry).toBeNull();
  expect(old.next_send_at).toBe('');
  expect(old.last_sent_at).toBe('');
  const p = S.QueueProgress.parse({
    ...base,
    email_retry: { error: 'İnternet bağlantısı yok.', since: '2026-12-18T07:00:00Z', last_attempt_at: '2026-12-18T07:05:00Z', next_attempt_at: '2026-12-18T07:10:00Z', attempts: 3 },
    next_send_at: '2026-12-18T07:10:00Z',
    last_sent_at: '2026-12-18T06:50:00Z',
  });
  expect(p.email_retry?.attempts).toBe(3);
  expect(p.next_send_at).toBe('2026-12-18T07:10:00Z');
  expect(S.QueueProgress.parse({ ...base, email_retry: null }).email_retry).toBeNull();
});

describe('site doğrulama şemaları', () => {
  test('yeni alanlar', () => {
    const r = S.CampaignCompanies.parse({ companies: [{ id: 1, name: 'Örnek Yazılım', website: 'https://ornek.com.tr', website_source: 'search', website_verified: false, website_confidence: 0.4, website_reasons: ['x'], contact_email: '', email_warning: '' }], counts: { unverified: 1, email_warning: 0 } });
    expect(r.companies[0].website_verified).toBe(false);
    expect(r.counts.unverified).toBe(1);
    expect(S.Parks.parse([{ slug: 'a', unverified: 4 }])[0].unverified).toBe(4);
    expect(S.QueueItem.parse({ id: 1, type: 'email', status: 'draft', tk_company_id: 3, unverified_site: true }).unverified_site).toBe(true);
  });
  test('eski biçim', () => {
    expect(S.Parks.parse([{ slug: 'a' }])[0].unverified).toBe(0);
    const q = S.QueueItem.parse({ id: 1, type: 'email', status: 'draft' });
    expect(q.unverified_site).toBe(false);
    expect(q.tk_company_id).toBeNull();
    const c = S.CampaignCompany.parse({ id: 1, name: 'Örnek Yazılım' });
    expect(c.website_verified).toBeNull();
    expect(c.website_reasons).toEqual([]);
  });
});
