/**
 * Backend yanıt şemaları. Biçimin kaynağı GERÇEK backend (backend/app/**), mock değil.
 * Her yanıt burada doğrulanır, tipler şemadan türetilir. Bilinmeyen alanlar atılır;
 * backend'in null döndürebildiği metin alanları '' olarak normalleştirilir.
 */
import { z } from 'zod';

// --- yardımcılar ---------------------------------------------------------------
export const str = () => z.string().nullish().transform((v) => v ?? '');
export const num = () => z.number().nullish().transform((v) => v ?? null);
export const bool = () =>
  z.union([z.boolean(), z.number()]).nullish().transform((v) => Boolean(v));
export const strList = () =>
  z.array(z.unknown()).nullish().transform((v) => (v ?? []).map((x) => (typeof x === 'string' ? x : JSON.stringify(x))));
const id = z.union([z.string(), z.number()]);
const anyDict = z.record(z.string(), z.unknown());

// --- giriş ----------------------------------------------------------------------
export const AuthStatus = z.object({ initialized: z.boolean(), setup_code_required: bool(), registration: z.string().optional() });
export const User = z.object({ id: id, email: z.string(), name: z.string(), is_admin: z.boolean(), created_at: z.string() });
export const Token = z.object({ token: z.string().min(1), expires_at: z.string(), user: User });
export const Invite = z.object({
  code: z.string(),
  note: z.string().nullable(),
  created_at: z.string(),
  expires_at: z.string(),
  used_by: z.union([z.string(), z.number()]).nullable(),
});
export const Invites = z.array(Invite);
export const AdminUser = User.extend({ last_seen: z.string().nullable() });
export const AdminUsers = z.array(AdminUser);
export type User = z.infer<typeof User>;
export type Invite = z.infer<typeof Invite>;
export type AdminUser = z.infer<typeof AdminUser>;
export const Ok = z.object({ ok: z.boolean().optional() }).loose();

// --- ayarlar, sırlar -------------------------------------------------------------
export const Settings = z
  .object({
    ai_eval_threshold: z.number(),
    outreach_threshold: z.number(),
    daily_invite_limit: z.number(),
    daily_email_limit: z.number(),
    cv_retention_days: z.number(),
    collect_times: z.array(z.string()),
    phone_cv_cache: z.number(),
    live_idle_minutes: z.number().optional(),
    /** Zamanlanmış arama; eski sunucuda yok. */
    search_schedule: z.object({ enabled: z.boolean(), times: z.array(z.string()) }).loose().optional(),
    // Faz B: Easy Apply. Eski sunucuda yoksa kapalı sayılır.
    easy_apply_enabled: z.boolean().optional(),
    easy_apply_daily_limit: z.number().optional(),
    easy_apply_min_interval_sec: z.number().optional(),
    easy_apply_remaining_today: z.number().nullish(),
    /** Toplu başvuru: form tamamsa motor kendisi gönderir. Eski sunucuda yok. */
    batch_auto_submit: z.boolean().optional(),
    /** Teknokent kampanyası süzgeçleri. Eski sunucuda yok. */
    campaign_settings: z
      .object({ cities_office: strList(), allow_remote: bool(), sector_filter: bool(), extra_keywords: strList() })
      .loose()
      .optional(),
  })
  .loose();
export type Settings = z.infer<typeof Settings>;

export const Secret = z.object({ name: z.string(), set: bool(), updated_at: str() });
export const Secrets = z.array(Secret);

// --- başvurular (platform/applications.py) -----------------------------------
export const Application = z.object({
  id: id,
  company: str(),
  position: str(),
  channel: str(),
  location: str(),
  applied_at: str(),
  status: str(),
  notes: str(),
  source_ref: str(),
  cv_path: str(),
  packet_id: z.string().nullish(),
  title: z.string().nullish(),
  stage: z.string().nullish(),
  stage_changed_at: z.string().nullish(),
  stage_note: z.string().nullish(),
});
export type Application = z.infer<typeof Application>;
export const Applications = z.array(Application);

export const ImportResult = anyDict;

// --- Arama Profili, Hayat Belgesi ----------------------------------------------
export const Profile = z.object({ text: str(), updated_at: str() });
export const KnowledgeDoc = z.object({ id: id, filename: str(), kind: str(), size: z.number().nullish().transform((v) => v ?? 0), created_at: str() });
export type KnowledgeDoc = z.infer<typeof KnowledgeDoc>;
export const KnowledgeDocs = z.array(KnowledgeDoc);
export const CvInfo = z.object({
  present: bool(),
  filename: z.string().nullish(),
  uploaded_at: z.string().nullish(),
  text_chars: z.number().nullish().transform((v) => v ?? 0),
  skills: z.array(z.string()).nullish().transform((v) => v ?? []),
  rescored: z.number().optional(),
});
export type CvInfo = z.infer<typeof CvInfo>;
export const Suggestion = z.object({ id: id, source_url: str(), text: str(), evidence: str(), status: str(), created_at: str() });
export type Suggestion = z.infer<typeof Suggestion>;
export const Suggestions = z.array(Suggestion);
export const EnrichState = z.object({
  running: bool(),
  started: bool().optional(),
  last: z
    .object({
      error: z.string().nullish(),
      read: z.number().nullish(),
      suggestions: z.number().nullish(),
      errors: z.array(z.object({ url: str(), error: str() }).loose()).nullish(),
    })
    .loose()
    .nullish(),
});
export type EnrichState = z.infer<typeof EnrichState>;

// --- sağlayıcılar ----------------------------------------------------------------
export const Provider = z.object({
  id: z.string(),
  type: z.string(),
  mode: z.string(),
  label: str(),
  model: str(),
  status: str(),
  last_error: str(),
  has_secret: bool(),
  created_at: str(),
});
export type Provider = z.infer<typeof Provider>;
export const Providers = z.array(Provider);
/** 8 görev -> sağlayıcı id; `models` görev başına isteğe bağlı model (yoksa sağlayıcı varsayılanı). */
export const ROUTING_TASKS = ['evaluate', 'cv', 'cover_letter', 'answers', 'outreach', 'alerts', 'validate', 'enrich'] as const;
export type RoutingTask = (typeof ROUTING_TASKS)[number];
const pid = z.string().nullish().transform((v) => v ?? null);
export const Routing = z.object({
  evaluate: pid,
  cv: pid,
  cover_letter: pid,
  answers: pid,
  outreach: pid,
  alerts: pid,
  validate: pid,
  enrich: pid,
  models: z.record(z.string(), z.string().nullable()).optional(),
  thinking: z.record(z.string(), z.string().nullable()).optional(),
});

/** GET /api/ai/recommendations: sağlayıcı türüne göre görev başına model/düşünme TAVSİYESİ. */
const Rec = z.object({ model: str(), thinking: z.string().nullish().transform((v) => v ?? null), reason: str() });
export type Rec = z.infer<typeof Rec>;
export const Recommendations = z.object({
  checked_at: str(),
  thinking_levels: z.array(z.string()).nullish().transform((v) => v ?? ['off', 'low', 'medium', 'high']),
  providers: z.array(
    z.object({ type: z.string(), mode: z.string(), label: str(), note: str(), sources: strList(), tasks: z.record(z.string(), Rec).nullish().transform((v) => v ?? {}) }),
  ),
});
export type Recommendations = z.infer<typeof Recommendations>;
export type Routing = z.infer<typeof Routing>;
export const ProviderTest = z.object({ ok: z.boolean(), error: str(), sample: str(), status: str() });

// --- ilanlar ---------------------------------------------------------------------
export const AiEval = z
  .object({
    score: z.number().nullish(),
    decision: z.string().nullish(),
    reasons: strList(),
    reason: str(),
    risks: strList(),
    evaluated_at: str(),
    score_version: z.number().nullish(),
    base: z.number().nullish(),
    breakdown: z.array(z.object({ points: z.number(), kind: str(), text: str() }).loose()).nullish(),
    notes: strList(),
    by: str(),
    profile_conflict: z.string().nullish(),
  })
  .loose();
export type AiEval = z.infer<typeof AiEval>;

/** Liste (_summary) ve detay (ham model_dump) farklı `ats` biçimleri döner; ikisi de kabul. */
export const Job = z.object({
  id: z.string(),
  source: str(),
  url: str(),
  title: str(),
  company: str(),
  location: str(),
  remote: z.boolean().nullish(),
  description: str(),
  apply_url: str(),
  apply_type: str(),
  posted_at: str(),
  collected_at: str(),
  salary: str(),
  status: str(),
  ats_score: num(),
  ats: anyDict.nullish().transform((v) => v ?? {}),
  ai_eval: anyDict.nullish().transform((v) => v ?? {}),
  notes: str(),
  tags: strList(),
  /** Firmanın kendi alan adı, logo için. Eski sunucuda yok, iş sitesiyse null. */
  company_domain: z.string().nullish(),
});
export type Job = z.infer<typeof Job>;
export const JobList = z.object({ jobs: z.array(Job), total: z.number() });
export const ManualJobResult = z.object({ id: z.string(), existing: bool() });
export const EvaluateOne = z.object({ job_id: z.string(), ai_eval: AiEval });
export const EvaluateBatch = anyDict;
/** POST /jobs/evaluate {outdated:true}: kilit doluysa `skipped` metni gelir. */
export const EvaluateOutdated = z
  .object({ evaluated: num(), candidates: num(), remaining_outdated: num(), skipped: str(), errors: z.array(z.unknown()).nullish() })
  .loose();
export const EvalStats = z.object({ outdated_evals: num(), evaluated: num(), unevaluated: num(), evaluating: z.boolean().nullish() }).loose();
/** POST /api/ai/stop: süren yapay zeka işini durdurur. */
export const AiStop = z.object({ stopped: bool(), what: z.array(z.string()).nullish().transform((v) => v ?? []) }).loose();
export type AiStop = z.infer<typeof AiStop>;

export const Source = z
  .object({
    id: z.string(),
    type: str(),
    name: str(),
    enabled: bool(),
    needs_browser: bool(),
    session: str(),
    queries: z.array(z.string()).nullish(),
    last_run: anyDict.nullish(),
  })
  .loose();
export type Source = z.infer<typeof Source>;
export const SourcesResp = z.object({ sources: z.array(Source) }).loose();

export const Alert = z.object({
  id: id,
  site: str(),
  query: str(),
  location: str(),
  status: str(),
  reason: str(),
  last_error: str(),
});
export type Alert = z.infer<typeof Alert>;
export const Alerts = z.object({ alerts: z.array(Alert) });

/** Telefonun yakaladığı iş uygulaması bildirimi (notify hattı). */
export const CapturedNotification = z.object({
  package: z.string(),
  app: z.string().nullish(),
  title: z.string().nullish(),
  text: z.string().nullish(),
  posted_at: z.union([z.string(), z.number()]).nullish(),
});
export type CapturedNotification = z.infer<typeof CapturedNotification>;
export const CapturedNotifications = z.object({ items: z.array(CapturedNotification) });

// --- başvuru paketi, başvuran ----------------------------------------------------
export const Applicant = z.object({
  values: z.record(z.string(), z.union([z.string(), z.number(), z.null()]).transform((v) => (v == null ? '' : String(v)))),
  fields: z.array(z.object({ key: z.string(), label: str() }).loose()),
});
export type Applicant = z.infer<typeof Applicant>;

export const Answer = z.object({ key: str(), question: str(), answer: str(), source: str() });
export type Answer = z.infer<typeof Answer>;
export const Packet = z.object({
  id: z.string(),
  job_id: z.string(),
  status: z.string(),
  lang: str(),
  cv_url: str(),
  cover_letter: str(),
  answers: z.array(Answer).nullish().transform((v) => v ?? []),
  removed: z
    .array(z.object({ section: str(), text: str(), reasons: strList() }).loose())
    .nullish()
    .transform((v) => v ?? []),
  rewrites: z
    .array(z.object({ section: str(), from: str(), to: str(), reasons: strList() }).loose())
    .nullish()
    .transform((v) => v ?? []),
  warnings: strList(),
  edit_warnings: strList(),
  company_duplicate: z.array(z.unknown()).nullish().transform((v) => v ?? []),
  company: str(),
  title: str(),
  apply_url: str(),
  error: str(),
  user_edited: bool(),
  created_at: str(),
  applied_at: str(),
});
export type Packet = z.infer<typeof Packet>;

/** GET /api/live/sites: uygulama içi giriş için site listesi. */
export const LiveSite = z
  .object({
    site: z.string().min(1),
    label: str(),
    login_url: z.string().url(),
    cookie_urls: z.array(z.string().url()).nullish().transform((v) => v ?? []),
    // Faz B1: eski sunucuda yoksa varsayılanlar (sunucuya erişilebilir, telefonda toplama yok).
    server_reachable: z.boolean().nullish().transform((v) => v ?? true),
    phone_collect: z.boolean().nullish().transform((v) => v ?? false),
    check: z.enum(['server', 'phone', 'none']).nullish().transform((v) => v ?? 'server'),
    // false: oturum yalnız telefonda, sunucuya çerez gönderilmez.
    store_cookies: z.boolean().nullish().transform((v) => v ?? true),
    // Yalnız üyelerin görebildiği sayfa; yoksa telefondaki oturum hep bilinmiyor.
    member_url: z.string().url().nullish().transform((v) => v ?? null),
    // member_url yoksa herkese açık sayfadaki oturum işaretleri (seçici ya da katlanmış metin).
    marker_check: z
      .object({
        url: z.string().url(),
        logged_out: z.array(z.object({ name: z.string(), selector: z.string().optional(), text: z.string().optional() })),
        logged_in: z.array(z.object({ name: z.string(), selector: z.string().optional(), text: z.string().optional() })),
      })
      .nullish()
      .transform((v) => v ?? null),
    // Oturum çerezi adları (yalnız varlık kontrolü).
    session_cookies: z.array(z.string()).nullish().transform((v) => v ?? []),
  })
  .loose();
export const LiveSites = z.array(LiveSite);
export type LiveSite = z.infer<typeof LiveSite>;
/** POST /api/live/cookies yanıtı. logged_in: true doğrulandı, false değil, null bilinmiyor. */
export const CookieImport = z
  .object({ ok: z.boolean(), site: str(), added: z.number().nullish().transform((v) => v ?? 0), logged_in: z.boolean().nullable().optional().transform((v) => v ?? null), reason: z.string().nullish() })
  .loose();
export type CookieImport = z.infer<typeof CookieImport>;
/** Sunucu oturum kontrolü nedeni. */
export const CheckReason = z.enum(['verified', 'not_logged_in', 'blocked', 'no_check', 'error', 'rate_limited']);
export type CheckReason = z.infer<typeof CheckReason>;
/** GET /api/live/sites/status: tarayıcı açmaz, son kontrol sonucunu verir. */
export const SiteStatus = z.object({
  site: z.string().min(1),
  cookies_present: z.boolean(),
  needs_reconnect: z.boolean().nullish().transform((v) => v ?? false),
  last_check: z.object({ at: z.string(), logged_in: z.boolean().nullable(), reason: CheckReason }).nullable(),
  /** Son toplama (sunucu ya da telefondan gelen ilanlar); eski sunucuda yok. */
  last_collect: z
    .object({ at: z.string(), count: z.number().nullish(), found: z.number().nullish(), source: z.string().nullish() })
    .loose()
    .nullish()
    .catch(null),
});
export type SiteStatus = z.infer<typeof SiteStatus>;
export const SiteStatuses = z.array(SiteStatus);
/** POST /api/live/sites/{site}/check */
export const SiteCheck = z.object({ site: z.string(), logged_in: z.boolean().nullable(), reason: CheckReason, cached: z.boolean().nullish() });
export type SiteCheck = z.infer<typeof SiteCheck>;
/** GET /api/jobs/phone-sources */
export const PhoneSource = z
  .object({
    site: z.string().min(1),
    urls: z.array(z.string().url()),
    max_per_url: z.number().int().positive(),
    // LinkedIn: ayrıntı adresi kalıbı ({id}) ve toplam ayrıntı sınırı; eski sunucuda yok.
    detail_url_template: z.string().nullish(),
    max_details: z.number().int().nonnegative().nullish(),
    // Son 30 günde bu siteden kaydedilmiş external_id'ler: ayrıntısı yeniden çekilmez. Eski sunucuda yok.
    known_ids: z.array(z.string()).nullish(),
  })
  .loose();
export type PhoneSource = z.infer<typeof PhoneSource>;
export const PhoneSources = z.array(PhoneSource);
/** POST /api/jobs/ingest gövdesindeki ilan. */
export const IngestJob = z.object({
  external_id: z.string().min(1),
  title: z.string().min(1),
  company: z.string(),
  location: z.string().optional(),
  url: z.string().url(),
  description: z.string().optional(),
  posted_at: z.string().optional(),
});
export type IngestJob = z.infer<typeof IngestJob>;
export const IngestResult = z.object({ received: z.number(), created: z.number(), updated: z.number(), skipped: z.number() });
export type IngestResult = z.infer<typeof IngestResult>;

// --- Claude bağlayıcısı (MCP) -----------------------------------------------------
export const McpInfo = z.object({ url: z.string(), configured: bool(), https: bool(), tools: strList() });
export const McpClient = z.object({
  client_id: z.string(),
  name: str(),
  redirect: str(),
  connected_at: num(),
  last_used_at: num(),
  expires_at: num(),
});
export type McpClient = z.infer<typeof McpClient>;
export const McpClients = z.array(McpClient);

// --- onay kuyruğu ------------------------------------------------------------------
export const QueueItem = z.object({
  id: z.number(),
  type: z.string(),
  status: z.string(),
  job_id: str(),
  job_title: str(),
  company: str(),
  to: str(),
  to_addr: str(),
  contact_name: str(),
  contact_title: str(),
  profile_url: str(),
  subject: str(),
  body: str(),
  attachment_name: str(),
  without_note: bool(),
  warnings: strList(),
  error: str(),
  created_at: str(),
  approved_at: str(),
  sent_at: str(),
  reply_at: str(),
  campaign: bool(),
  campaign_park: str(),
  draft_source: str(),
  review: z.object({ ok: bool(), issues: strList(), revised: bool() }).loose().nullish(),
});
export type QueueItem = z.infer<typeof QueueItem>;
export const Queue = z.array(QueueItem);
const Limit = z.object({ limit: z.number(), sent: z.number(), remaining: z.number() });
export const QueueProgress = z.object({
  sent: z.number(),
  total: z.number(),
  queued: z.number(),
  running: bool(),
  limits: z.record(z.string(), Limit),
  linkedin_pause: z.object({ reason: str(), message: str(), until: str() }).loose().nullish(),
  note_quota_exhausted: bool(),
  login_wall: bool(),
});
export type QueueProgress = z.infer<typeof QueueProgress>;
export const ApproveResult = z.object({
  queued: z.number(),
  ids: z.array(z.number()),
  rejected: z.array(z.object({ id: id, reason: str() })),
  progress: QueueProgress.optional(),
});
export const OutreachResult = z
  .object({ created: z.array(z.unknown()).nullish(), skipped: strList(), notes: strList() })
  .loose();
export const Inbox = z
  .object({
    configured: bool(),
    ok: z.boolean().nullish(),
    checked_at: str(),
    replies: num(),
    bounces: num(),
    auto_replies: num(),
    error: str(),
  })
  .loose();
export type Inbox = z.infer<typeof Inbox>;

// --- Faz B: kayıtlı cevaplar, paylaşılan adres ---------------------------------
export const SavedAnswer = z.object({ id: z.union([z.string(), z.number()]).transform(String), question: z.string(), value: z.string() }).loose();
export type SavedAnswer = z.infer<typeof SavedAnswer>;
/** Liste düz dizi ya da {items} olarak gelebilir. */
export const SavedAnswers = z
  .union([z.array(SavedAnswer), z.object({ items: z.array(SavedAnswer) }).loose()])
  .transform((v) => (Array.isArray(v) ? v : v.items));
/** POST /api/jobs/save-url */
export const SaveUrlResult = z.object({ job_id: z.union([z.string(), z.number()]).transform(String), created: z.boolean().nullish() }).loose();
export type SaveUrlResult = z.infer<typeof SaveUrlResult>;

const count = () => z.number().nullish().transform((v) => v ?? 0);
/** POST /api/search/runs, GET /api/search/runs/latest */
export const SearchRun = z
  .object({
    id: z.union([z.string(), z.number()]).transform(String),
    phase: z.string(),
    status: z.string(),
    counts: z
      .object({ saved_found: count(), saved_evaluated: count(), internet_found: count(), internet_evaluated: count(), recommended: count() })
      .loose()
      .nullish()
      .transform((v) => v ?? { saved_found: 0, saved_evaluated: 0, internet_found: 0, internet_evaluated: 0, recommended: 0 }),
    started_at: str(),
    finished_at: z.string().nullish(),
    error: z.string().nullish(),
    /** Bu çalışmada toplanıp henüz değerlendirilmemiş ilan; eski sunucuda yok. */
    collected_new: count(),
    /** Parça parça ilerleme; eski sunucuda yok. */
    progress: z
      .object({
        server: z.object({ state: str(), detail: z.union([z.array(z.string()), z.string()]).nullish() }).loose().nullish(),
        phone: z
          .object({
            state: str(),
            sites: z.record(z.string(), z.object({ done: count(), total: count() }).loose().nullish()).nullish(),
          })
          .loose()
          .nullish(),
        ai: z.object({ done: count(), total: count() }).loose().nullish(),
      })
      .loose()
      .nullish()
      .catch(null),
  })
  .loose();
export type SearchRun = z.infer<typeof SearchRun>;
export const SearchRunMaybe = SearchRun.nullable();

const ACTIVITY_KINDS = ['evaluated', 'recommended', 'packet_ready', 'packet_generating', 'applied', 'approvals', 'collected', 'prefiltered'];
const ActivityItem = z.object({ kind: z.string(), job_id: z.union([z.string(), z.number()]).nullish().transform((v) => (v == null ? null : String(v))), text: str(), at: str() }).loose();
/** GET /api/activity/today: yapay zekanın bugün yaptıklarının özeti. */
export const Activity = z
  .object({
    date: str(),
    provider: z.object({ label: str(), ok: bool(), note: z.string().nullish(), resets_at: z.string().nullish() }).loose().nullish(),
    evaluated: num(),
    recommended: num(),
    packets_ready: num(),
    packets_generating: num(),
    applied: num(),
    pending_approvals: num(),
    /** Ön süzgecin elediği ilan sayısı. */
    prefiltered: num(),
    last_collect_at: z.string().nullish(),
    /** Claude'un henüz bakmadığı kayıtlı ilan sayısı. */
    saved_waiting: num(),
    last_run: z.unknown().optional().transform((v) => {
      const r = SearchRun.safeParse(v);
      return r.success ? r.data : null;
    }),
    items: z
      .array(z.unknown())
      .catch([])
      .transform((l) => l.flatMap((x) => {
        const r = ActivityItem.safeParse(x);
        return r.success && ACTIVITY_KINDS.includes(r.data.kind) && r.data.text ? [r.data] : [];
      })),
  })
  .loose();
export type Activity = z.infer<typeof Activity>;

// --- Arama planı ------------------------------------------------------------------
export const PlaceMode = z.enum(['office', 'remote', 'any']);
export type PlaceMode = z.infer<typeof PlaceMode>;
export const PlanLevel = z.enum(['intern', 'entry', 'junior']);
export type PlanLevel = z.infer<typeof PlanLevel>;
/** GET/PUT /api/search-plan. Eski ya da bilinmeyen değerler atlanır. */
export const SearchPlan = z
  .object({
    keywords: z.array(z.string()).catch([]).transform((l) => l.map((x) => x.trim()).filter(Boolean)),
    places: z
      .array(z.unknown())
      .catch([])
      .transform((l) =>
        l.flatMap((x) => {
          const r = z.object({ name: z.string().catch(''), mode: PlaceMode.catch('any') }).safeParse(x);
          return r.success ? [r.data] : [];
        }),
      ),
    levels: z.array(z.unknown()).catch([]).transform((l) => l.flatMap((x) => (PlanLevel.safeParse(x).success ? [x as PlanLevel] : []))),
    posted_within_days: z.number().int().positive().nullish(),
    updated_at: z.string().nullish(),
    source: z.string().nullish(),
    stale: z.boolean().nullish().transform((v) => v ?? false),
  })
  .loose();
export type SearchPlan = z.infer<typeof SearchPlan>;
export type SearchPlanInput = { keywords: string[]; places: { name: string; mode: PlaceMode }[]; levels: PlanLevel[]; posted_within_days: number | null };

// --- teknokent kampanyası ----------------------------------------------------------
const cnt = () => z.number().nullish().transform((v) => v ?? 0);
export const Park = z
  .object({ slug: z.string(), name: str(), city: str(), firms: cnt(), with_email: cnt(), emailed: cnt(), replied: cnt(), bounced: cnt(), last_scan_at: str() })
  .loose();
export type Park = z.infer<typeof Park>;
export const Parks = z.array(Park);
export const CampaignJob = z
  .object({
    id: id.nullish(), kind: str(), slug: str(), state: str(), phase: str(), done: cnt(), total: cnt(), detail: str(), error: str(),
    result: z.object({ prepared: cnt(), remaining: cnt(), revised: cnt(), reason: str() }).loose().nullish(),
    parks_total: cnt(), parks_done: cnt(),
    current_park: z.object({ slug: str(), name: str() }).loose().nullish(),
    results: z
      .array(z.object({ slug: str(), name: str(), found: cnt(), new: cnt(), with_email: cnt(), error: str() }).loose())
      .nullish()
      .transform((v) => v ?? []),
  })
  .loose();
export type CampaignJob = z.infer<typeof CampaignJob>;
export const CampaignJobCurrent = CampaignJob.nullable();
export const ParkPreview = z
  .object({ found: cnt(), sample: z.array(z.union([z.string(), z.object({ name: str() }).loose()])).nullish().transform((v) => v ?? []) })
  .loose();
export type ParkPreview = z.infer<typeof ParkPreview>;
export const PrepareResult = z
  .object({
    mode: str(),
    job_id: id.nullish(),
    candidates: cnt(),
    prepared: cnt(),
    skipped: z.record(z.string(), z.number()).nullish().transform((v) => v ?? {}),
    reason: str(),
    template: z.object({ subject: str(), body: str() }).loose().nullish(),
  })
  .loose();
export type PrepareResult = z.infer<typeof PrepareResult>;

// --- asistan ---------------------------------------------------------------------
export const AssistantMessage = z.object({ id: id, role: z.string(), text: str(), created_at: str() });
export const AssistantReply = z.object({ thread_id: id, message: AssistantMessage });
export const AssistantThreadItem = z.object({ id: id, title: str(), job_id: id.nullish().transform((v) => v ?? null), updated_at: str() });
export const AssistantThreads = z.array(AssistantThreadItem);
export const AssistantThread = z.object({
  id: id,
  title: str(),
  job_id: id.nullish().transform((v) => v ?? null),
  messages: z.array(AssistantMessage).nullish().transform((v) => v ?? []),
});
export type AssistantMessage = z.infer<typeof AssistantMessage>;
export type AssistantThreadItem = z.infer<typeof AssistantThreadItem>;
export type AssistantThread = z.infer<typeof AssistantThread>;
