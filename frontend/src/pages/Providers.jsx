import { useState } from 'react';
import { PlugZap, Trash2 } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { TASKS } from '../lib/tasks.js';
import ProviderForm from '../components/ProviderForm.jsx';
import { PROVIDER_TYPES } from '../lib/providers.js';
import { ErrorBox, Loading, Notice, PageHead, Spinner } from '../components/ui.jsx';

const ST = { ok: ['Çalışıyor', 'pill-apply'], untested: ['Denenmedi', 'pill-maybe'], error: ['Hata', 'pill-danger'] };

export default function Providers() {
  const toast = useToast();
  const prov = useAsync(api.ai.providers, []);
  const routing = useAsync(api.ai.routing, []);
  const [busy, setBusy] = useState('');
  const list = prov.data || [];

  async function test(p) {
    setBusy(p.id);
    try { const r = await api.ai.testProvider(p.id); toast(r.ok === false ? (r.detail || 'Bağlantı başarısız.') : 'Bağlantı başarılı.', r.ok === false ? 'err' : 'ok'); prov.reload(); } catch (e) { toast(e.message, 'err'); } finally { setBusy(''); }
  }
  async function remove(p) {
    if (!window.confirm(`“${p.label}” silinsin mi? Atandığı görevler boşta kalır.`)) return;
    try { await api.ai.removeProvider(p.id); prov.reload(); routing.reload(); } catch (e) { toast(e.message, 'err'); }
  }
  async function assign(task, id) {
    const next = { ...routing.data, [task]: id || null };
    routing.setData(next);
    try { await api.ai.setRouting(next); toast('Atama kaydedildi.'); } catch (e) { toast(e.message, 'err'); routing.reload(); }
  }

  return (
    <div className="page">
      <PageHead title="Sağlayıcılar" />
      <div className="stack">
        {prov.loading && !prov.data ? <Loading rows={2} /> : prov.error ? <ErrorBox error={prov.error} onRetry={prov.reload} /> : list.length === 0 ? (
          <Notice kind="warn">Henüz sağlayıcı yok. Aşağıdan ekle, yoksa ilanlar değerlendirilemez.</Notice>
        ) : (
          <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
            {list.map((p) => {
              const [l, c] = ST[p.status] || [p.status, 'pill-skip'];
              return (
                <li key={p.id} className="card stack" style={{ gap: 8 }}>
                  <div className="row">
                    <div className="grow"><div className="card-title">{p.label}</div><div className="tiny muted">{PROVIDER_TYPES[p.type]?.label || p.type} · {p.mode === 'cli' ? 'CLI / abonelik' : 'API anahtarı'}{p.model ? ` · ${p.model}` : ''}</div></div>
                    <span className={`pill ${c}`}>{l}</span>
                  </div>
                  <div className="row">
                    <button className="btn btn-sm grow" onClick={() => test(p)} disabled={busy === p.id}>{busy === p.id ? <Spinner /> : <PlugZap size={18} aria-hidden="true" />}Bağlantıyı dene</button>
                    <button className="btn btn-sm btn-danger" onClick={() => remove(p)} aria-label={`${p.label} sağlayıcısını sil`}><Trash2 size={18} aria-hidden="true" /></button>
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        <h2 className="section-title">Görev bazında atama</h2>
        {routing.data && (
          <div className="card">
            {TASKS.map(([k, label, hint]) => (
              <div className="list-item" key={k} style={{ flexWrap: 'wrap' }}>
                <div className="grow" style={{ minWidth: 140 }}><label htmlFor={`r-${k}`} className="card-title">{label}</label><div className="tiny muted">{hint}</div></div>
                <select id={`r-${k}`} className="select" style={{ width: 'auto', minWidth: 160 }} value={routing.data[k] || ''} onChange={(e) => assign(k, e.target.value)} disabled={list.length === 0}>
                  <option value="">Atanmadı</option>
                  {list.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
                </select>
              </div>
            ))}
          </div>
        )}

        <h2 className="section-title">Yeni sağlayıcı</h2>
        <div className="card"><ProviderForm onAdded={() => { toast('Sağlayıcı eklendi.'); prov.reload(); }} /></div>
      </div>
    </div>
  );
}
