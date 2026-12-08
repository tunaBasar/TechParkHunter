// Sözleşmeye (docs/api_contract.md) uygun sahte veri katmanı. Kişi ve şirketler tamamen kurgusaldır.
const lag = (ms = 150) => new Promise((r) => setTimeout(r, ms));
const ago = (d) => new Date(Date.now() - d * 864e5).toISOString();

const db = {
  initialized: true,
  settings: {
    ai_eval_threshold: 40, outreach_threshold: 70, daily_invite_limit: 10, daily_email_limit: 10,
    cv_retention_days: 30, collect_times: ['08:30', '13:30', '19:30'], phone_cv_cache: 10,
  },
  profile: { text: 'Konum: Ankara ve uzaktan.\nKıdem: junior / yeni mezun, 0-2 yıl.\nYazım tarzı: sade, abartısız, kısa cümleler.\nHariç tutulan şirketler: (henüz yok)', updated_at: ago(2) },
  docs: [
    { id: 'd1', filename: 'hayat_belgesi.md', kind: 'md', size: 18200, created_at: ago(3) },
    { id: 'd2', filename: 'ornek_cv.pdf', kind: 'pdf', size: 52400, created_at: ago(9) },
  ],
  suggestions: [
    { id: 's1', source_url: 'https://github.com/ornek-kisi/yol-haritasi', text: 'Açık kaynak: "yol-haritasi" deposu, rota optimizasyonu için Python kütüphanesi (42 yıldız).', status: 'pending' },
    { id: 's2', source_url: 'https://ornek-blog.dev/yazilar/fastapi-ile-kuyruk', text: 'Blog yazısı: "FastAPI ile görev kuyruğu" (2025), arka plan işleri anlatımı.', status: 'pending' },
  ],
  providers: [],
  mcpClients: [{ client_id: 'c1', name: 'Claude', redirect: 'https://claude.ai/api/mcp/auth_callback', connected_at: Math.floor(Date.now() / 1000) - 86400 * 2, last_used_at: Math.floor(Date.now() / 1000) - 3600, expires_at: Math.floor(Date.now() / 1000) + 86400 * 28 }],
  routing: { evaluate: null, cv: null, cover_letter: null, answers: null, outreach: null, alerts: null, enrich: null, validate: null },
  sources: [
    { id: 'linkedin', type: 'linkedin', name: 'LinkedIn', enabled: true, needs_browser: true, session: 'logged_in', last_run: null },
    { id: 'indeed', type: 'indeed', name: 'Indeed', enabled: true, needs_browser: true, session: 'logged_out', last_run: null },
    { id: 'kariyernet', type: 'kariyernet', name: 'Kariyer.net', enabled: true, needs_browser: true, session: 'logged_in', last_run: null },
    { id: 'youthall', type: 'youthall', name: 'Youthall', enabled: false, needs_browser: true, session: 'logged_out', last_run: null },
    { id: 'jobgether', type: 'jobgether', name: 'Jobgether', enabled: false, needs_browser: true, session: 'unknown', last_run: null },
    { id: 'remoteok', type: 'remoteok', name: 'RemoteOK', enabled: true, needs_browser: false, session: 'not_required', last_run: null },
    { id: 'wwr_backend', type: 'rss', name: 'We Work Remotely — Back-End', enabled: true, needs_browser: false, session: 'not_required', last_run: null },
  ],
  alerts: [
    { id: 1, site: 'linkedin', query: 'junior yazılım geliştirici', location: 'Ankara', status: 'proposed', reason: '', last_error: '' },
    { id: 2, site: 'kariyernet', query: 'yazılım mühendisi stajyer', location: 'Uzaktan', status: 'proposed', reason: '', last_error: '' },
    { id: 3, site: 'indeed', query: 'python backend', location: 'Türkiye', status: 'active', reason: '', last_error: '' },
  ],
};

const J = (id, title, company, location, source, decision, score, reason, extra = {}) => ({
  id, title, company, location, source, url: 'https://example.com/ilan/' + id, apply_url: 'https://example.com/basvur/' + id,
  apply_type: 'external', remote: /uzaktan/i.test(location), salary: '', tags: ['python', 'api'], status: 'new',
  posted_at: ago(1), collected_at: ago(0.2), notes: '',
  description: `${title} rolü için ${company} ekibine katılacak bir geliştirici arıyoruz.\n\nSorumluluklar:\n- REST servisleri geliştirmek ve bakımını yapmak\n- Kod incelemelerine katılmak\n- Test yazmak\n\nAradığımız özellikler:\n- Python ya da benzeri bir dilde temel deneyim\n- Git ve SQL bilgisi\n- Takım çalışmasına yatkınlık`,
  ats: { base_score: score - 6, score: score - 2, knockouts: [], flags: [], matched: ['Python', 'REST API', 'Git'], missing: ['Docker'], lang: 'tr' },
  ai_eval: { decision, score, reason, risks: [], },
  ...extra,
});
db.jobs = [
  J('j1', 'Junior Backend Geliştirici', 'Örnek Yazılım A.Ş.', 'Ankara, ODTÜ Teknokent', 'linkedin', 'apply', 88, 'Python ve API deneyimi ilanla örtüşüyor, konum uygun, kıdem junior.'),
  J('j2', 'Yazılım Mühendisi (Uzaktan)', 'Kuzey Bulut Teknoloji', 'Uzaktan', 'remoteok', 'apply', 81, 'Uzaktan çalışma ve Python yığını örtüşüyor. Maaş bilgisi yok.', { ai_eval: { decision: 'apply', score: 81, reason: 'Uzaktan çalışma ve Python yığını örtüşüyor. Maaş bilgisi yok.', risks: ['Maaş aralığı belirtilmemiş'] } }),
  J('j3', 'Veri Mühendisi Stajyeri', 'Deneme Veri Çözümleri', 'Ankara, Bilkent Cyberpark', 'kariyer', 'maybe', 62, 'Veri hattı işi ilgi alanına yakın ama stajyer pozisyonu, ücret belirsiz.'),
  J('j4', 'Mobil Uygulama Geliştirici', 'Mavi Kapı Yazılım', 'İstanbul', 'indeed', 'maybe', 55, 'React Native istiyor, belgede sınırlı deneyim var. İstanbul ofiste.', { ats: { base_score: 48, score: 53, knockouts: [], flags: ['Ofiste çalışma'], matched: ['JavaScript'], missing: ['React Native', 'Swift'], lang: 'tr' } }),
  J('j5', 'Kıdemli Java Mimarı', 'Büyük Banka Teknoloji', 'İstanbul', 'linkedin', 'skip', 18, '8+ yıl kıdem istiyor, kıdem uyumsuz.', { ats: { base_score: 15, score: 18, knockouts: [], signals: ['En az 8 yıl deneyim isteniyor'], flags: [], matched: [], missing: ['Java', 'Spring'], lang: 'tr' } }),
  J('j6', 'Full Stack Developer', 'Nimbus Labs', 'Remote (EU)', 'wwr', 'maybe', 49, 'İngilizce ilan, saat dilimi şartı var. Teknik uyum orta.', { ats: { base_score: 44, score: 47, knockouts: [], flags: ['Saat dilimi: CET'], matched: ['Python', 'SQL'], missing: ['TypeScript'], lang: 'en' } }),
  J('j7', 'QA Otomasyon Mühendisi', 'Yıldız Savunma Sistemleri', 'Ankara', 'youthall', 'skip', 30, 'Savunma sanayi filtresi: profilde hariç tutulmuş.'),
  J('j8', 'Python Developer', 'Orman Dijital', 'Eskişehir', 'indeed', 'apply', 74, 'Python odaklı, junior dostu, Eskişehir Teknokent.'),
  J('j9', 'Yeni ilan, henüz değerlendirilmedi', 'Taze Teknoloji', 'Ankara', 'linkedin', null, 0, '', { ai_eval: {}, ats: { base_score: 40, score: 44, knockouts: [], flags: [], matched: ['Python'], missing: [], lang: 'tr' } }),
];
db.applications = [
  { id: 1, company: 'Örnek Yazılım A.Ş.', position: 'Junior Backend Geliştirici', channel: 'linkedin', location: '', applied_at: ago(1) || '', status: 'applied', notes: '', source_ref: '', cv_path: '' },
  { id: 2, company: 'Deneme Veri Çözümleri', position: 'Veri Analisti', channel: 'kariyer', location: '', applied_at: ago(6) || '', status: 'interview', notes: '', source_ref: '', cv_path: '' },
  { id: 3, company: 'Orman Dijital', position: 'Python Developer', channel: 'indeed', location: '', applied_at: '', status: 'packet_ready', notes: '', source_ref: '', cv_path: '' },
  { id: 4, company: 'Mavi Kapı Yazılım', position: 'Frontend Geliştirici', channel: 'e-posta', location: '', applied_at: ago(20) || '', status: 'rejected', notes: '', source_ref: '', cv_path: '' },
];
db.queue = [
  { id: 'q1', type: 'email', to: 'ik@ornekyazilim.example', company: 'Örnek Yazılım A.Ş.', subject: 'Junior Backend Geliştirici başvurusu', body: 'Merhaba,\n\nJunior Backend Geliştirici ilanınız için başvurdum. Python ve REST API konusunda çalıştığım projeleri özgeçmişimde bulabilirsiniz.\n\nİyi çalışmalar.', to_addr: 'ik@ornekyazilim.example', job_title: 'Junior Backend Geliştirici', attachment_name: 'CV.pdf', warnings: [] },
  { id: 'q2', type: 'email', to: 'insankaynaklari@ormandijital.example', company: 'Orman Dijital', subject: 'Python Developer pozisyonu hakkında', body: 'Merhaba,\n\nPython Developer pozisyonuyla ilgileniyorum. Cover letter ve CV ekte.\n\nSaygılarımla.', to_addr: 'insankaynaklari@ormandijital.example', attachment_name: 'CV.pdf', warnings: ['e-posta alan adı firmayla eşleşmiyor'] },
  { id: 'q3', type: 'linkedin_invite', to: 'Ayşe Örnek (İşe Alım Uzmanı)', company: 'Örnek Yazılım A.Ş.', subject: '', body: 'Merhaba Ayşe Hanım, Junior Backend ilanınız için başvurdum. Bağlanmak isterim.', profile_url: 'https://www.linkedin.com/in/ornek/', without_note: false, warnings: [] },
  { id: 'q4', type: 'linkedin_invite', to: 'Mert Deneme (Teknik İK)', company: 'Deneme Veri Çözümleri', subject: '', body: 'Merhaba Mert Bey, veri mühendisliği stajı için başvurdum, tanışmak isterim.', profile_url: 'https://www.linkedin.com/in/deneme/', without_note: false, warnings: [] },
];
db.companies = [
  { id: 'c1', name: 'Örnek Yazılım A.Ş.', sector: 'Yazılım', website: 'https://ornek.example', source_name: 'ODTÜ Teknokent', application_status: 'not_applied', description: 'Kurumsal yazılım ve API çözümleri.' },
  { id: 'c2', name: 'Deneme Veri Çözümleri', sector: 'Veri', website: 'https://deneme.example', source_name: 'Bilkent Cyberpark', application_status: 'applied', description: 'Veri hattı ve analitik.' },
  { id: 'c3', name: 'Orman Dijital', sector: 'E-ticaret', website: 'https://orman.example', source_name: 'Eskişehir Teknokent', application_status: 'not_applied', description: 'Perakende yazılımı.' },
  { id: 'c4', name: 'Yıldız Savunma Sistemleri', sector: 'Savunma', website: 'https://yildiz.example', source_name: 'ODTÜ Teknokent', application_status: 'not_applied', description: 'Gömülü yazılım.' },
];

const find = (list, id) => list.find((x) => String(x.id) === String(id));
db.packets = {};
db.applicant = { first_name: 'Deneme', middle_name: '', last_name: 'Kişi', email: 'deneme@ornek.example', phone: '+90 555 000 00 00', city: 'Ankara', postal_code: '', country: 'Türkiye', linkedin: '', github: '', portfolio: '' };
const APPLICANT_FIELDS = [['first_name', 'Ad'], ['middle_name', 'İkinci ad'], ['last_name', 'Soyad'], ['cv_display_name', "CV'de görünen ad (isteğe bağlı)"], ['email', 'E-posta'], ['phone', 'Telefon'], ['city', 'Şehir'], ['district', 'İlçe'], ['postal_code', 'Posta kodu'], ['country', 'Ülke'], ['address', 'Adres'], ['linkedin', 'LinkedIn'], ['github', 'GitHub'], ['portfolio', 'Portfolyo / web sitesi']].map(([key, label]) => ({ key, label }));
function mockPacket(jobId, j) {
  const id = 'pk' + Date.now();
  return {
    id, job_id: jobId, status: 'generating', lang: 'tr', company: j?.company || '', title: j?.title || '',
    cv_path: 'x', cv_url: `/api/packets/${id}/cv.pdf`, created_at: new Date().toISOString(), applied_at: null,
    cover_letter: 'Merhaba,\n\nPython ile REST servisleri geliştirdiğim projelerim bu ilanla örtüşüyor.\n\nDeneme Kişi',
    answers: [
      { key: 'why_company', question: 'Neden bu şirket?', answer: 'Ekibin API odaklı işleri ilgimi çekiyor.', source: 'life_doc' },
      { key: 'salary', question: 'Maaş beklentisi', answer: 'Görüşmede konuşabiliriz.', source: 'profile' },
    ],
    removed: [{ section: 'summary', text: '5 yıl Kubernetes deneyimim var.', reasons: ['Teknoloji Hayat Belgesinde yok: Kubernetes'] }],
    rewrites: [{ section: 'summary', from: 'API projelerinde lider oldum.', to: 'API projelerinde geliştirici olarak çalıştım.', reasons: ['abartı'] }],
    warnings: j?.company === 'Örnek Yazılım A.Ş.' ? ['Örnek Yazılım A.Ş. şirketine daha önce başvurulmuş (1 kayıt). Doldurma için açık onay gerekir.'] : [],
    company_duplicate: j?.company === 'Örnek Yazılım A.Ş.' ? [{ source: 'applications', company: j.company }] : [],
    edit_warnings: [], cv: {}, cv_info: { fits_one_page: true }, error: '',
  };
}
const PDF = '%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF';

export async function mockRequest(method, fullPath, body, blob) {
  await lag();
  const [path, query = ''] = fullPath.split('?');
  const q = new URLSearchParams(query);
  const err = (status, detail) => Object.assign(new Error(detail), { status });
  let m;

  if (blob) return new Blob([PDF], { type: 'application/pdf' });
  if (path === '/auth/status') return { initialized: db.initialized, setup_code_required: !db.initialized };
  if (path === '/auth/setup') { db.initialized = true; return { token: 'mock-token' }; }
  if (path === '/auth/login') {
    if (body?.password === 'yanlis') throw err(401, 'Şifre yanlış.');
    return { token: 'mock-token', expires_at: ago(-30) };
  }
  if (path === '/auth/logout') return { ok: true };
  if (path === '/settings') { if (method === 'PUT') Object.assign(db.settings, body); return { ...db.settings }; }
  if (path === '/secrets') return [];
  if (path === '/export') return new Blob(['{}'], { type: 'application/zip' });
  if (path === '/import') return { imported: { applications: 3, docs: 1 } };
  if (path === '/applications') {
    if (!q.get('grouped')) return db.applications;
    return db.applications.map((a) => ({ company: a.company, positions: [a.position], channels: [a.channel], status: a.status,
      first_applied_at: a.applied_at, last_applied_at: a.applied_at, count: 1, items: [a] }));
  }
  if (path === '/push/vapid-key') return { key: 'BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U' };
  if (path === '/push/subscribe') return { ok: true };
  if (path === '/profile/prompt') {
    if (method === 'PUT') db.profile = { text: body.text, updated_at: new Date().toISOString() };
    return db.profile;
  }
  if (path === '/knowledge/docs') {
    if (method === 'POST') {
      const f = body.file;
      const d = { id: 'd' + Date.now(), filename: f?.name || 'belge.txt', kind: (f?.name || '').split('.').pop(), size: f?.size || 0, created_at: new Date().toISOString() };
      db.docs.push(d);
      return d;
    }
    return db.docs;
  }
  if ((m = path.match(/^\/knowledge\/docs\/(.+)$/))) { db.docs = db.docs.filter((d) => d.id !== m[1]); return { ok: true }; }
  if (path === '/knowledge/enrich') return method === 'POST' ? { started: true } : { running: false, last: { urls: 3, read: 2, suggestions: 2, errors: [{ url: 'https://ornek-blog.dev/kapali', error: 'Sayfa okunamadı (403)' }] } };
  if (path === '/knowledge/suggestions') return db.suggestions;
  if ((m = path.match(/^\/knowledge\/suggestions\/(.+)\/(accept|reject)$/))) {
    const s = find(db.suggestions, m[1]);
    if (s) s.status = m[2] === 'accept' ? 'accepted' : 'rejected';
    return s;
  }
  if (path === '/mcp/info') return { url: 'https://api.ornek.dev/mcp', configured: true, https: true, tools: ['search_jobs', 'get_job', 'evaluate_job', 'get_search_profile', 'update_search_profile', 'search_life_document', 'suggest_life_document_addition', 'list_approval_queue', 'add_queue_draft', 'list_applications', 'application_stats', 'search_companies'] };
  if (path === '/mcp/clients') return db.mcpClients;
  if ((m = path.match(/^\/mcp\/clients\/(.+)$/))) { db.mcpClients = db.mcpClients.filter((c) => c.client_id !== decodeURIComponent(m[1])); return { ok: true }; }
  if (path === '/ai/providers') {
    if (method === 'POST') {
      const p = { id: 'p' + Date.now(), type: body.type, mode: body.mode, label: body.label || body.type, status: 'untested' };
      p.model = body.model || '';
      db.providers.push(p);
      return p;
    }
    return db.providers;
  }
  if ((m = path.match(/^\/ai\/providers\/(.+)\/test$/))) {
    const p = find(db.providers, m[1]);
    if (p) p.status = 'ok';
    return { ok: true, status: 'ok' };
  }
  if ((m = path.match(/^\/ai\/providers\/([^/]+)$/))) {
    db.providers = db.providers.filter((p) => p.id !== m[1]);
    Object.keys(db.routing).forEach((k) => { if (db.routing[k] === m[1]) db.routing[k] = null; });
    return { ok: true };
  }
  if (path === '/ai/routing') { if (method === 'PUT') Object.assign(db.routing, body); return db.routing; }
  if (path === '/jobs/' || path === '/jobs') {
    let l = db.jobs;
    if (q.get('decision')) l = l.filter((j) => j.ai_eval?.decision === q.get('decision'));
    if (q.get('status')) l = l.filter((j) => j.status === q.get('status'));
    return { jobs: l, total: l.length };
  }
  if (path === '/jobs/evaluate') return { evaluated: 4 };
  if (path === '/jobs/manual') {
    const t = body.text || body.url || '';
    const id = 'jm' + Date.now();
    db.jobs.unshift(J(id, body.title || 'Elle eklenen ilan', body.company || 'Şirket belirtilmedi', body.location || '-', 'manuel', null, 0, '', { url: body.url || '', description: body.text || '', ai_eval: {} }));
    if (!t) throw err(422, 'Link ya da ilan metni gerekli.');
    return { id };
  }
  if (path === '/jobs/collect') return { collected: 3, new: 1 };
  if (path === '/jobs/sources') return { sources: db.sources, title_keywords: [] };
  if ((m = path.match(/^\/jobs\/sources\/(.+)$/))) { Object.assign(find(db.sources, m[1]) || {}, body); return find(db.sources, m[1]); }
  if ((m = path.match(/^\/jobs\/([^/]+)\/evaluate$/))) {
    const j = find(db.jobs, m[1]);
    j.ai_eval = { decision: 'maybe', score: 58, reason: 'Teknik uyum orta, kıdem uygun görünüyor. Ayrıntı için açıklamayı oku.', risks: ['Maaş belirtilmemiş'] };
    return j;
  }
  if ((m = path.match(/^\/jobs\/([^/]+)$/))) {
    const j = find(db.jobs, m[1]);
    if (!j) throw err(404, 'İlan bulunamadı.');
    if (method === 'PATCH') Object.assign(j, body);
    return j;
  }
  if (path === '/alerts') return { alerts: db.alerts };
  if ((m = path.match(/^\/alerts\/(.+)\/(approve|reject)$/))) {
    const a = find(db.alerts, m[1]);
    if (a) a.status = m[2] === 'approve' ? 'active' : 'rejected';
    return a;
  }
  if (path === '/companies/' || path === '/companies') {
    let l = db.companies;
    const s = (q.get('search') || '').toLowerCase();
    if (s) l = l.filter((c) => c.name.toLowerCase().includes(s));
    return { companies: l, total: l.length, page: 1, per_page: 20, total_pages: 1 };
  }
  if (path === '/queue') {
    const t = q.get('type');
    return db.queue.filter((x) => (!t || x.type === t) && (x.status || 'draft') !== 'sent').map((x) => ({ status: 'draft', ...x }));
  }
  if (path === '/queue/approve') { db.queue = db.queue.filter((x) => !body.ids.includes(x.id)); return { queued: body.ids.length, rejected: [] }; }
  if (path === '/queue/progress') return { sent: 0, total: 0, queued: 0, running: false, limits: { email: { limit: 10, sent: 0, remaining: 10 }, linkedin_invite: { limit: 10, sent: 0, remaining: 10 } }, linkedin_pause: null, note_quota_exhausted: false, login_wall: false };
  if (path === '/queue/linkedin/resume') return { ok: true };
  if (path === '/outreach/inbox') return { configured: true, ok: null, checked_at: '' };
  if (path === '/outreach/inbox/check') return { configured: true, ok: true, checked_at: new Date().toISOString(), replies: 0, bounces: 0, auto_replies: 0 };
  if ((m = path.match(/^\/jobs\/(.+)\/outreach$/))) return { created: [], skipped: ['Örnek veri: taslak üretilmedi.'], notes: [] };
  if (path === '/applicant') {
    if (method === 'PUT') Object.assign(db.applicant, body.values || {});
    return { values: { ...db.applicant }, fields: APPLICANT_FIELDS };
  }
  if ((m = path.match(/^\/jobs\/([^/]+)\/packet$/))) {
    if (method === 'POST') {
      const j = find(db.jobs, m[1]);
      const p = mockPacket(m[1], j);
      db.packets[p.id] = p;
      setTimeout(() => { p.status = 'ready'; }, 1500);
      return p;
    }
    const p = Object.values(db.packets).filter((x) => x.job_id === m[1]).pop();
    if (!p) throw err(404, 'Bu ilan için paket yok.');
    return p;
  }
  if ((m = path.match(/^\/packets\/([^/]+)\/fill$/))) {
    const p = db.packets[m[1]];
    if (p.company_duplicate.length && !body.confirm_company_duplicate) throw err(409, `${p.company} şirketine daha önce başvurulmuş. Devam etmek için açıkça onayla.`);
    return { session_id: 'ornek', state: 'starting' };
  }
  if ((m = path.match(/^\/packets\/([^/]+)\/applied$/))) {
    const p = db.packets[m[1]];
    Object.assign(p, { status: 'applied', applied_at: new Date().toISOString() });
    return p;
  }
  if ((m = path.match(/^\/packets\/([^/]+)$/))) {
    const p = db.packets[m[1]];
    if (!p) throw err(404, 'Paket bulunamadı.');
    if (method === 'PATCH') Object.assign(p, body, { user_edited: true, edit_warnings: [] });
    return p;
  }
  if (path === '/live/sessions') return [];
  if (path === '/live/login') return { session_id: 'ornek', state: 'starting' };
  if ((m = path.match(/^\/live\/([^/]+)$/))) return method === 'DELETE' ? { ok: true } : { id: m[1], kind: 'apply', state: 'ready', reason: 'Son adımdasın: kontrol edip Başvur\'a sen bas.', report: {} };
  if ((m = path.match(/^\/queue\/(.+)$/))) {
    if (method === 'DELETE') { db.queue = db.queue.filter((x) => x.id !== m[1]); return { ok: true }; }
    Object.assign(find(db.queue, m[1]) || {}, body);
    return find(db.queue, m[1]);
  }
  throw err(404, 'Sahte veri katmanında bu uç nokta yok: ' + path);
}
