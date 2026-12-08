import { mockRequest } from './mock.js';

export const API_BASE = (import.meta.env.VITE_API_BASE || '').replace(/\/$/, '');
export const USE_MOCKS = import.meta.env.VITE_USE_MOCKS === '1';
const TOKEN_KEY = 'tph_token';

export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

function fail(status, detail) {
  const e = new Error(detail || `İstek başarısız (${status})`);
  e.status = status;
  return e;
}

async function parseError(res) {
  let detail = null;
  try {
    const d = await res.json();
    if (typeof d.detail === 'string') detail = d.detail;
  } catch {
    // gövde JSON değil
  }
  return fail(res.status, detail);
}

function qs(params) {
  const p = new URLSearchParams();
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') p.set(k, v);
  });
  const s = p.toString();
  return s ? `?${s}` : '';
}

/** Ana istek: Bearer token, 401'de girişe yönlendirme olayı. */
async function request(method, path, body, { auth = true, form = false, blob = false } = {}) {
  if (USE_MOCKS) {
    if (blob) return mockRequest('GET', path, null, true);
    return mockRequest(method, path, form ? Object.fromEntries(body.entries()) : body);
  }
  const headers = {};
  const token = getToken();
  if (auth && token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined && !form) headers['Content-Type'] = 'application/json';
  let res;
  try {
    res = await fetch(`${API_BASE}/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    });
  } catch {
    throw fail(0, 'Sunucuya ulaşılamadı. İnternet bağlantını kontrol et.');
  }
  if (res.status === 401 && auth) {
    setToken(null);
    window.dispatchEvent(new Event('tph:unauthorized'));
  }
  if (!res.ok) throw await parseError(res);
  if (blob) return res.blob();
  if (res.status === 204) return null;
  return res.json();
}

/** Henüz var olmayan (Faz 3) uç noktalar: 404/501 ya da ağ hatasında sahte veriye düşer. */
async function soft(method, path, body) {
  try {
    return await request(method, path, body);
  } catch (e) {
    if (e.status === 404 || e.status === 405 || e.status === 501 || e.status === 0) {
      return mockRequest(method, path, body);
    }
    throw e;
  }
}

const get = (p, params) => request('GET', p + qs(params));
const send = (m, p, b) => request(m, p, b ?? {});

export const api = {
  auth: {
    status: () => request('GET', '/auth/status', undefined, { auth: false }),
    setup: (password, setup_code) => request('POST', '/auth/setup', setup_code ? { password, setup_code } : { password }, { auth: false }),
    login: (password) => request('POST', '/auth/login', { password }, { auth: false }),
    logout: () => request('POST', '/auth/logout', {}),
  },
  settings: {
    get: () => get('/settings'),
    put: (data) => send('PUT', '/settings', data),
  },
  exportUrl: () => request('GET', '/export', undefined, { blob: true }),
  importZip: (file) => {
    const fd = new FormData();
    fd.append('file', file);
    return request('POST', '/import', fd, { form: true });
  },
  applications: () => get('/applications'),
  applicationsGrouped: () => get('/applications?grouped=1'),
  push: {
    vapidKey: () => get('/push/vapid-key'),
    subscribe: (sub) => send('POST', '/push/subscribe', sub),
  },
  profile: {
    get: () => get('/profile/prompt'),
    put: (text) => send('PUT', '/profile/prompt', { text }),
  },
  knowledge: {
    docs: () => get('/knowledge/docs'),
    upload: (file) => {
      const fd = new FormData();
      fd.append('file', file);
      return request('POST', '/knowledge/docs', fd, { form: true });
    },
    remove: (id) => request('DELETE', `/knowledge/docs/${id}`),
    enrich: () => send('POST', '/knowledge/enrich'),
    enrichStatus: () => get('/knowledge/enrich'),
    suggestions: () => get('/knowledge/suggestions'),
    decide: (id, accept) => send('POST', `/knowledge/suggestions/${id}/${accept ? 'accept' : 'reject'}`),
  },
  ai: {
    providers: () => get('/ai/providers'),
    addProvider: (p) => send('POST', '/ai/providers', p),
    testProvider: (id) => send('POST', `/ai/providers/${id}/test`),
    removeProvider: (id) => request('DELETE', `/ai/providers/${id}`),
    routing: () => get('/ai/routing'),
    setRouting: (r) => send('PUT', '/ai/routing', r),
  },
  jobs: {
    list: (params) => get('/jobs/', params),
    get: (id) => get(`/jobs/${id}`),
    patch: (id, data) => send('PATCH', `/jobs/${id}`, data),
    evaluate: (id) => send('POST', `/jobs/${id}/evaluate`),
    evaluateAll: (data) => send('POST', '/jobs/evaluate', data),
    manual: (data) => send('POST', '/jobs/manual', data),
    collect: () => send('POST', '/jobs/collect', { sources: null }),
    sources: () => get('/jobs/sources'),
    setSource: (id, data) => send('PUT', `/jobs/sources/${id}`, data),
  },
  alerts: {
    list: () => get('/alerts'),
    decide: (id, approve) => send('POST', `/alerts/${id}/${approve ? 'approve' : 'reject'}`),
  },
  companies: (params) => get('/companies/', params),
  // Faz 3: uç nokta yoksa örnek veriyle çalışır
  packets: {
    cv: (id) => request('GET', `/packets/${id}/cv.pdf`, undefined, { blob: true }),
    forJob: (jobId) => get(`/jobs/${jobId}/packet`),
    create: (jobId, force = false) => send('POST', `/jobs/${jobId}/packet`, { force }),
    get: (id) => get(`/packets/${id}`),
    patch: (id, data) => send('PATCH', `/packets/${id}`, data),
    fill: (id, confirm = false) => send('POST', `/packets/${id}/fill`, { confirm_company_duplicate: confirm }),
    applied: (id) => send('POST', `/packets/${id}/applied`),
  },
  applicant: {
    get: () => get('/applicant'),
    put: (values) => send('PUT', '/applicant', { values }),
  },
  live: {
    sessions: () => get('/live/sessions'),
    info: (id) => get(`/live/${id}`),
    close: (id) => request('DELETE', `/live/${id}`),
    login: (site) => send('POST', '/live/login', { site }),
  },
  mcp: {
    info: () => get('/mcp/info'),
    clients: () => get('/mcp/clients'),
    revoke: (id) => request('DELETE', `/mcp/clients/${encodeURIComponent(id)}`),
  },
  queue: {
    list: (type) => soft('GET', `/queue${qs({ type })}`),
    patch: (id, data) => soft('PATCH', `/queue/${id}`, data),
    remove: (id) => soft('DELETE', `/queue/${id}`),
    approve: (ids) => soft('POST', '/queue/approve', { ids }),
    progress: () => soft('GET', '/queue/progress'),
    resumeLinkedin: () => soft('POST', '/queue/linkedin/resume'),
  },
  outreach: {
    inbox: () => soft('GET', '/outreach/inbox'),
    checkInbox: () => soft('POST', '/outreach/inbox/check'),
    draftForJob: (jobId, data) => soft('POST', `/jobs/${jobId}/outreach`, data || {}),
  },
};

export function liveUrl(sessionId) {
  const base = API_BASE || window.location.origin;
  return `${base.replace(/^http/, 'ws')}/api/live/${sessionId}?token=${encodeURIComponent(getToken() || '')}`;
}

// GET /jobs/sources gerçek backend'de `{...ayarlar, sources: [...]}` nesnesi döner.
export function sourceList(data) {
  if (Array.isArray(data)) return data;
  return Array.isArray(data?.sources) ? data.sources : [];
}
