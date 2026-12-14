import { z } from 'zod';
import { qs, request } from './client';
import * as S from './schemas';

export type UploadFile = { uri: string; name: string; mimeType?: string | null; file?: Blob | null };

/** React Native FormData dosya nesnesi; web hedefinde gerçek File/Blob kullanılır. */
export function fileForm(f: UploadFile): FormData {
  const fd = new FormData();
  if (f.file) fd.append('file', f.file as Blob, f.name);
  else fd.append('file', { uri: f.uri, name: f.name, type: f.mimeType || 'application/octet-stream' } as unknown as Blob);
  return fd;
}

export const RESCORE_TIMEOUT_MS = 600_000;
const get = <T extends z.ZodType>(p: string, s: T) => request('GET', p, s);
const send = <T extends z.ZodType>(m: string, p: string, s: T, body: unknown = {}) => request(m, p, s, { body });

export type JobFilter = { status?: string; decision?: 'apply' | 'maybe' | 'skip'; q?: string; limit?: number; sort?: 'fit' };
export type ParkInput = { name: string; city: string; list_url: string; detail_pattern?: string };
export type ProviderInput = { type: string; mode: string; label: string; secret?: string; model?: string };

export const api = {
  auth: {
    status: (server: string) => request('GET', '/auth/status', S.AuthStatus, { auth: false, server, timeoutMs: 15_000 }),
    setup: (server: string, d: { setup_code: string; email: string; name: string; password: string }) =>
      request('POST', '/auth/setup', S.Token, { auth: false, server, body: d }),
    login: (server: string, email: string, password: string) =>
      request('POST', '/auth/login', S.Token, { auth: false, server, body: { email, password } }),
    register: (server: string, d: { invite_code: string; email: string; name: string; password: string }) =>
      request('POST', '/auth/register', S.Token, { auth: false, server, body: d }),
    me: () => get('/auth/me', S.User),
    logout: () => send('POST', '/auth/logout', S.Ok),
    changePassword: (current_password: string, new_password: string) => send('POST', '/auth/password', S.Ok, { current_password, new_password }),
  },
  account: {
    remove: (password: string) => send('DELETE', '/account', S.Ok, { password }),
  },
  admin: {
    invites: () => get('/admin/invites', S.Invites),
    createInvite: (note: string) => send('POST', '/admin/invites', S.Invite, note ? { note } : {}),
    revokeInvite: (code: string) => send('DELETE', `/admin/invites/${encodeURIComponent(code)}`, S.Ok),
    users: () => get('/admin/users', S.AdminUsers),
    removeUser: (id: string | number) => send('DELETE', `/admin/users/${id}`, S.Ok),
  },
  settings: {
    get: () => get('/settings', S.Settings),
    put: (data: Partial<S.Settings>) => send('PUT', '/settings', S.Settings, data),
  },
  secrets: {
    list: () => get('/secrets', S.Secrets),
    put: (name: string, value: string) => send('PUT', `/secrets/${encodeURIComponent(name)}`, S.Secret, { value }),
  },
  importZip: (f: UploadFile) => request('POST', '/import', S.ImportResult, { form: fileForm(f) }),
  assistant: {
    send: (d: { text: string; thread_id?: string | number | null; job_id?: string | number | null }) => {
      const body: Record<string, unknown> = { text: d.text };
      if (d.thread_id != null) body.thread_id = d.thread_id;
      if (d.job_id != null) body.job_id = d.job_id;
      return request('POST', '/assistant/messages', S.AssistantReply, { body, timeoutMs: 180_000 });
    },
    threads: () => get('/assistant/threads', S.AssistantThreads),
    thread: (id: string | number) => get(`/assistant/threads/${encodeURIComponent(String(id))}`, S.AssistantThread),
    remove: (id: string | number) => send('DELETE', `/assistant/threads/${encodeURIComponent(String(id))}`, S.Ok),
  },
  applications: () => get('/applications', S.Applications),
  activityToday: () => get('/activity/today', S.Activity),
  setApplicationStage: (id: string | number, stage: string, note?: string) =>
    send('PATCH', `/applications/${encodeURIComponent(String(id))}`, S.Application.loose(), note == null ? { stage } : { stage, note }),
  profile: {
    get: () => get('/profile/prompt', S.Profile),
    put: (text: string) => send('PUT', '/profile/prompt', S.Profile, { text }),
  },
  knowledge: {
    docs: () => get('/knowledge/docs', S.KnowledgeDocs),
    upload: (f: UploadFile) => request('POST', '/knowledge/docs', S.KnowledgeDoc, { form: fileForm(f) }),
    remove: (id: string | number) => request('DELETE', `/knowledge/docs/${id}`, S.Ok),
    enrich: () => send('POST', '/knowledge/enrich', S.EnrichState.partial().loose()),
    enrichStatus: () => get('/knowledge/enrich', S.EnrichState),
    suggestions: () => get('/knowledge/suggestions', S.Suggestions),
    decide: (id: string | number, accept: boolean) =>
      send('POST', `/knowledge/suggestions/${id}/${accept ? 'accept' : 'reject'}`, z.unknown()),
  },
  ai: {
    providers: () => get('/ai/providers', S.Providers),
    stop: () => send('POST', '/ai/stop', S.AiStop),
    addProvider: (p: ProviderInput) => send('POST', '/ai/providers', S.Provider, p),
    testProvider: (id: string) => send('POST', `/ai/providers/${id}/test`, S.ProviderTest),
    removeProvider: (id: string) => request('DELETE', `/ai/providers/${id}`, S.Ok),
    routing: () => get('/ai/routing', S.Routing),
    setRouting: (r: S.Routing) => send('PUT', '/ai/routing', S.Routing, r),
    recommendations: () => get('/ai/recommendations', S.Recommendations),
    preset: (provider_id: string, tasks?: string[]) => send('POST', '/ai/routing/preset', S.Routing, tasks ? { provider_id, tasks } : { provider_id }),
  },
  jobs: {
    list: (f: JobFilter = {}) => get(`/jobs/${qs({ limit: 100, ...f })}`, S.JobList),
    get: (id: string) => get(`/jobs/${encodeURIComponent(id)}`, S.Job),
    patch: (id: string, data: { status?: string; notes?: string }) =>
      send('PATCH', `/jobs/${encodeURIComponent(id)}`, z.object({ success: z.boolean() }), data),
    evaluate: (id: string, force = false) => send('POST', `/jobs/${encodeURIComponent(id)}/evaluate`, S.EvaluateOne, force ? { force: true } : {}),
    evaluateAll: (data: { force?: boolean; limit?: number }) => send('POST', '/jobs/evaluate', S.EvaluateBatch, data),
    /** Eski yöntemle puanlanmış açık ilanları yeniden puanlar. Yalnız kullanıcı basınca. */
    // 30 ilan birkaç dakika sürer: 120 sn varsayılanı isteği keser ve kullanıcı yeniden basar. 10 dk.
    evaluateOutdated: (limit = 30) => request('POST', '/jobs/evaluate', S.EvaluateOutdated, { body: { outdated: true, limit }, timeoutMs: RESCORE_TIMEOUT_MS }),
    evalStats: () => get('/jobs/eval-stats', S.EvalStats),
    manual: (data: { url?: string; text?: string; title?: string; company?: string; location?: string }) =>
      send('POST', '/jobs/manual', S.ManualJobResult, data),
    sources: () => get('/jobs/sources', S.SourcesResp),
    setSource: (id: string, data: { enabled?: boolean }) => send('PUT', `/jobs/sources/${id}`, z.unknown(), data),
    outreach: (id: string, data: { force?: boolean; ensure_packet?: boolean } = {}) =>
      send('POST', `/jobs/${encodeURIComponent(id)}/outreach`, S.OutreachResult, data),
  },
  alerts: {
    list: () => get('/alerts', S.Alerts),
    decide: (id: string | number, approve: boolean) => send('POST', `/alerts/${id}/${approve ? 'approve' : 'reject'}`, z.unknown()),
    notifications: (limit = 5) => get(`/alerts/notifications${qs({ limit })}`, S.CapturedNotifications),
    uploadNotifications: (items: { package: string; app: string; title: string; text: string; posted_at: string }[]) =>
      send('POST', '/alerts/notifications', z.unknown(), { items }),
  },
  applicant: {
    get: () => get('/applicant', S.Applicant),
    put: (values: Record<string, string>) => send('PUT', '/applicant', S.Applicant, { values }),
  },
  packets: {
    forJob: (jobId: string) => get(`/jobs/${encodeURIComponent(jobId)}/packet`, S.Packet),
    create: (jobId: string, force = false) => send('POST', `/jobs/${encodeURIComponent(jobId)}/packet`, S.Packet, { force }),
    patch: (id: string, data: { cover_letter?: string; answers?: S.Answer[] }) => send('PATCH', `/packets/${id}`, S.Packet, data),
    applied: (id: string) => send('POST', `/packets/${id}/applied`, S.Packet),
  },
  live: {
    sites: () => get('/live/sites', S.LiveSites),
    /** Gövde çerez değerleri içerir: loglanmaz, önbelleğe alınmaz (useMutation ile çağırma). */
    cookies: (body: { site: string; cookies: { name: string; value: string; url: string }[]; user_agent?: string }) =>
      send('POST', '/live/cookies', S.CookieImport, body),
    status: () => get('/live/sites/status', S.SiteStatuses),
    /** Oturum kontrolü özeti: çerez değeri ve sorgu dizesi yok. */
    checkLog: (body: { site: string; result: string; reason: string; final_host: string; final_path: string; flags: Record<string, boolean | null>; markers?: string[] }) =>
      send('POST', '/live/check-log', S.Ok, body),
    check: (site: string) => send('POST', `/live/sites/${encodeURIComponent(site)}/check`, S.SiteCheck),
  },
  fill: {
    savedAnswers: () => get('/fill/saved-answers', S.SavedAnswers),
    updateAnswer: (id: string, value: string) => send('PATCH', `/fill/saved-answers/${encodeURIComponent(id)}`, S.SavedAnswer, { value }),
    removeAnswer: (id: string) => request('DELETE', `/fill/saved-answers/${encodeURIComponent(id)}`, S.Ok),
  },
  saveUrl: (body: { url: string; title?: string; text?: string }) => send('POST', '/jobs/save-url', S.SaveUrlResult, body),
  searchPlan: {
    get: () => get('/search-plan', S.SearchPlan.nullable()),
    put: (plan: S.SearchPlanInput) => send('PUT', '/search-plan', S.SearchPlan, plan),
    /** Yapay zeka Arama Profili'nden önerir ve kaydeder; sağlayıcı yoksa 409. */
    suggest: () => send('POST', '/search-plan/suggest', S.SearchPlan),
  },
  search: {
    start: () => send('POST', '/search/runs', S.SearchRun),
    latest: () => get('/search/runs/latest', S.SearchRunMaybe),
    phoneDone: (id: string, found: number) => send('POST', `/search/runs/${encodeURIComponent(id)}/phone-done`, S.SearchRun, { found }),
    collectStop: (id: string) => send('POST', `/search/runs/${encodeURIComponent(id)}/collect-stop`, z.object({ to_evaluate: z.number().nullish() }).loose()),
    phoneProgress: (id: string, site: string, done: number, total: number) =>
      send('POST', `/search/runs/${encodeURIComponent(id)}/phone-progress`, z.unknown(), { site, done, total }),
  },
  phone: {
    sources: () => get('/jobs/phone-sources', S.PhoneSources),
    ingest: (site: string, jobs: S.IngestJob[]) => send('POST', '/jobs/ingest', S.IngestResult, { site, jobs: jobs.slice(0, 200) }),
  },
  mcp: {
    info: () => get('/mcp/info', S.McpInfo),
    clients: () => get('/mcp/clients', S.McpClients),
    revoke: (id: string) => request('DELETE', `/mcp/clients/${encodeURIComponent(id)}`, S.Ok),
  },
  campaign: {
    parks: () => get('/campaign/parks', S.Parks),
    scan: (slug: string) => send('POST', `/campaign/parks/${encodeURIComponent(slug)}/scan`, S.Ok),
    scanMany: (slugs: string[]) => send('POST', '/campaign/scan', S.Ok, { slugs }),
    job: () => get('/campaign/jobs/current', S.CampaignJobCurrent),
    cancel: () => send('POST', '/campaign/jobs/current/cancel', S.Ok),
    preview: (d: ParkInput) => send('POST', '/campaign/parks', S.ParkPreview, { ...d, dry_run: true }),
    addPark: (d: ParkInput) => send('POST', '/campaign/parks', S.Ok, { ...d, dry_run: false }),
    prepare: (slugs: string[], opts: { limit?: number; use_template?: boolean } = {}) => send('POST', '/campaign/prepare', S.PrepareResult, { slugs, ...opts }),
  },
  queue: {
    list: (type: string, campaign?: boolean) => get(`/queue${qs({ type, campaign: campaign || undefined })}`, S.Queue),
    patch: (id: number, data: Partial<Pick<S.QueueItem, 'subject' | 'body' | 'to_addr' | 'without_note'>> & { status?: 'draft' }) =>
      send('PATCH', `/queue/${id}`, S.QueueItem, data),
    remove: (id: number) => request('DELETE', `/queue/${id}`, S.Ok),
    approve: (ids: number[]) => send('POST', '/queue/approve', S.ApproveResult, { ids }),
    progress: () => get('/queue/progress', S.QueueProgress),
    resumeLinkedin: () => send('POST', '/queue/linkedin/resume', S.Ok),
  },
  outreach: {
    inbox: () => get('/outreach/inbox', S.Inbox),
    checkInbox: () => send('POST', '/outreach/inbox/check', z.unknown()),
  },
};
