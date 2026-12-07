import { useState } from 'react';
import { Building2, ExternalLink, Search } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync } from '../lib/hooks.js';
import { Empty, ErrorBox, Loading, PageHead } from '../components/ui.jsx';

const ST = { not_applied: ['Başvurulmadı', 'pill-skip'], applied: ['Başvuruldu', 'pill-info'], interview: ['Mülakat', 'pill-apply'], rejected: ['Reddedildi', 'pill-danger'] };

export default function Companies() {
  const [q, setQ] = useState('');
  const [term, setTerm] = useState('');
  const { data, error, loading, reload } = useAsync(() => api.companies({ search: term, per_page: 50 }), [term]);
  const rows = data?.companies || [];
  return (
    <div className="page">
      <PageHead title="Teknokent firmaları" />
      <form role="search" className="row" style={{ marginBottom: 12 }} onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()); }}>
        <label className="sr-only" htmlFor="cq">Firma ara</label>
        <input id="cq" className="input grow" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Firma ara" />
        <button className="btn icon-btn" aria-label="Ara"><Search size={20} aria-hidden="true" /></button>
      </form>
      {loading && !data ? <Loading /> : error ? <ErrorBox error={error} onRetry={reload} /> : rows.length === 0 ? (
        <Empty icon={Building2} title="Firma bulunamadı" />
      ) : (
        <>
          <p className="tiny muted" style={{ marginBottom: 8 }}>{data.total} firma</p>
          <ul className="stack two-col" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
            {rows.map((c) => {
              const [l, cls] = ST[c.application_status] || [c.application_status, 'pill-skip'];
              return (
                <li key={c.id} className="card stack" style={{ gap: 6 }}>
                  <div className="row" style={{ alignItems: 'flex-start' }}>
                    <div className="grow"><div className="card-title">{c.name}</div><div className="tiny muted">{[c.sector, c.source_name].filter(Boolean).join(' · ')}</div></div>
                    <span className={`pill ${cls}`}>{l}</span>
                  </div>
                  {c.description && <p className="small clamp2">{c.description}</p>}
                  {c.website && <a className="small row" href={c.website} target="_blank" rel="noopener noreferrer" style={{ minHeight: 44 }}><ExternalLink size={16} aria-hidden="true" />Web sitesi<span className="sr-only"> (yeni sekmede açılır)</span></a>}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}
