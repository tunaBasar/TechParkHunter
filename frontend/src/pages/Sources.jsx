import { useNavigate } from 'react-router-dom';
import { BellPlus, Check, KeyRound, LogIn, ShieldCheck, X } from 'lucide-react';
import { api, sourceList } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { Empty, ErrorBox, Loading, PageHead, Switch } from '../components/ui.jsx';

// Kaynak kimliği -> canlı giriş sitesi (POST /api/live/login).
const LOGIN_SITE = { linkedin: 'linkedin', indeed: 'indeed', kariyernet: 'kariyernet', kariyer: 'kariyernet', youthall: 'youthall' };

export default function Sources() {
  const toast = useToast();
  const nav = useNavigate();
  const src = useAsync(api.jobs.sources, []);
  const al = useAsync(api.alerts.list, []);

  async function toggle(s, enabled) {
    try { await api.jobs.setSource(s.id, { enabled }); src.reload(); } catch (e) { toast(e.message, 'err'); }
  }
  async function decide(a, ok) {
    try { await api.alerts.decide(a.id, ok); toast(ok ? 'Alarm kurulacak.' : 'Alarm reddedildi.'); al.reload(); } catch (e) { toast(e.message, 'err'); }
  }
  async function login(s) {
    try { const r = await api.live.login(LOGIN_SITE[s.type] || LOGIN_SITE[s.id] || s.id); nav(`/canli/${r.session_id}`); } catch (e) { toast(e.message, 'err'); }
  }
  // GET /alerts gerçek backend'de {alerts: [{id, site, query, location, status: proposed|approved|active|rejected}]} döner.
  const alerts = Array.isArray(al.data) ? al.data : (al.data?.alerts || []);
  const suggested = alerts.filter((a) => a.status === 'proposed');
  const active = alerts.filter((a) => a.status === 'active' || a.status === 'approved');

  return (
    <div className="page">
      <PageHead title="Kaynaklar" />
      {src.loading && !src.data ? <Loading rows={3} /> : src.error ? <ErrorBox error={src.error} onRetry={src.reload} /> : (
        <div className="card">
          {sourceList(src.data).map((s) => (
            <div className="list-item" key={s.id}>
              <div className="grow">
                <div className="card-title">{s.name}</div>
                <div className="tiny muted row" style={{ gap: 4 }}>
                  {s.needs_browser ? (s.session === 'logged_in' ? <><ShieldCheck size={14} aria-hidden="true" />Oturum açık</> : <><KeyRound size={14} aria-hidden="true" />Oturum yok, sunucuda giriş gerekli</>) : 'Girişsiz kaynak'}
                </div>
              </div>
              {(LOGIN_SITE[s.type] || LOGIN_SITE[s.id]) && <button className="btn btn-sm" onClick={() => login(s)} aria-label={`${s.name} için sunucu tarayıcısında giriş yap`}><LogIn size={18} aria-hidden="true" />Giriş yap</button>}
              <Switch checked={!!s.enabled} onChange={(v) => toggle(s, v)} label={`${s.name} kaynağı`} />
            </div>
          ))}
        </div>
      )}

      <h2 className="section-title">Önerilen iş alarmları</h2>
      <p className="hint" style={{ marginBottom: 8 }}>Yapay zeka Arama Profiline göre alarm önerir. Onayladığında otomasyon alarmı kurar.</p>
      {al.loading && !al.data ? <Loading rows={2} /> : al.error ? <ErrorBox error={al.error} onRetry={al.reload} /> : suggested.length === 0 ? (
        <Empty icon={BellPlus} title="Bekleyen alarm önerisi yok" />
      ) : (
        <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {suggested.map((a) => (
            <li key={a.id} className="card stack" style={{ gap: 10 }}>
              <div><div className="card-title">{a.query}</div><div className="small muted">{a.site}{a.location ? ` · ${a.location}` : ''}</div></div>
              <div className="row">
                <button className="btn btn-primary grow" onClick={() => decide(a, true)}><Check size={20} aria-hidden="true" />Onayla</button>
                <button className="btn grow" onClick={() => decide(a, false)}><X size={20} aria-hidden="true" />Reddet</button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {active.length > 0 && (
        <>
          <h2 className="section-title">Aktif alarmlar</h2>
          <div className="card">{active.map((a) => <div className="list-item" key={a.id}><div className="grow"><div className="card-title">{a.query}</div><div className="tiny muted">{a.site}{a.location ? ` · ${a.location}` : ''}</div></div><span className="pill pill-apply">{a.status === 'active' ? 'Aktif' : 'Kurulacak'}</span></div>)}</div>
        </>
      )}
    </div>
  );
}
