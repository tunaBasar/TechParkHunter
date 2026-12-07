import { useState } from 'react';
import { Briefcase, FileDown } from 'lucide-react';
import { api } from '../lib/api.js';
import { getCv, openBlob } from '../lib/cvCache.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { Empty, ErrorBox, Loading, PageHead, Spinner } from '../components/ui.jsx';
import { fmtDate } from '../lib/format.js';

const STATUS = {
  applied: ['Başvuruldu', 'pill-info'], interview: ['Mülakat', 'pill-apply'], rejected: ['Reddedildi', 'pill-danger'],
  packet_ready: ['Paket hazır', 'pill-maybe'], shortlisted: ['Listede', 'pill-info'], skipped: ['Geçildi', 'pill-skip'],
};

export default function Applications() {
  const { data, error, loading, reload } = useAsync(api.applications, []);
  const toast = useToast();
  const [busy, setBusy] = useState('');

  async function openCv(a) {
    setBusy(a.id);
    try {
      const { blob, cached } = await getCv(a.packet_id, `${a.company} - ${a.title || a.position}`);
      if (cached) toast('CV telefondaki önbellekten açıldı.');
      openBlob(blob);
    } catch (e) { toast(e.message, 'err'); } finally { setBusy(''); }
  }

  const rows = data || [];
  return (
    <div className="page">
      <PageHead title="Başvurularım" />
      {loading && !data ? <Loading /> : error ? <ErrorBox error={error} onRetry={reload} /> : rows.length === 0 ? (
        <Empty icon={Briefcase} title="Henüz başvuru yok">Başvurduğun ya da içe aktardığın başvurular burada listelenir.</Empty>
      ) : (
        <ul className="stack two-col" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
          {rows.map((a) => {
            const [label, cls] = STATUS[a.status] || [a.status, 'pill-skip'];
            return (
              <li key={a.id} className="card stack" style={{ gap: 8 }}>
                <div className="row" style={{ alignItems: 'flex-start' }}>
                  <div className="grow"><div className="card-title">{a.title || a.position}</div><div className="small muted">{a.company}</div></div>
                  <span className={`pill ${cls}`}>{label}</span>
                </div>
                <div className="row tiny muted"><span className="grow">{a.source || a.channel}{a.applied_at ? ` · ${fmtDate(a.applied_at)}` : ''}</span>
                  {a.packet_id && (
                    <button className="btn btn-sm" onClick={() => openCv(a)} disabled={busy === a.id}>
                      {busy === a.id ? <Spinner /> : <FileDown size={18} aria-hidden="true" />} CV
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
