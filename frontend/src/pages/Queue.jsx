import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Eye, Mail, Pencil, Send, Trash2, UserPlus } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { ConfirmSheet, Empty, ErrorBox, Loading, Notice, PageHead, Sheet } from '../components/ui.jsx';

const TABS = [['email', 'Mail', Mail], ['linkedin_invite', 'LinkedIn daveti', UserPlus]];

export default function Queue() {
  const toast = useToast();
  const [type, setType] = useState('email');
  const { data, error, loading, reload } = useAsync(() => api.queue.list(type), [type]);
  const [sel, setSel] = useState(new Set());
  const [edit, setEdit] = useState(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  const rows = data || [];
  const chosen = rows.filter((r) => sel.has(r.id));
  const toggle = (id) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const all = rows.length > 0 && chosen.length === rows.length;

  async function approve() {
    setBusy(true);
    try {
      await api.queue.approve(chosen.map((r) => r.id));
      toast(`${chosen.length} taslak gönderim sırasına alındı. Limitli ve aralıklı gönderilir.`);
      setSel(new Set()); setConfirm(false); reload();
    } catch (e) { toast(e.message, 'err'); } finally { setBusy(false); }
  }
  async function saveEdit() {
    try { await api.queue.patch(edit.id, { subject: edit.subject, body: edit.body }); setEdit(null); reload(); } catch (e) { toast(e.message, 'err'); }
  }
  async function remove(r) {
    try { await api.queue.remove(r.id); setSel((s) => { const n = new Set(s); n.delete(r.id); return n; }); reload(); } catch (e) { toast(e.message, 'err'); }
  }

  return (
    <div className="page" style={{ paddingBottom: chosen.length ? 96 : 0 }}>
      <PageHead title="Onay kuyruğu">
        <Link to="/canli/ornek" className="btn btn-sm"><Eye size={18} aria-hidden="true" />Canlı görünüm</Link>
      </PageHead>
      <div className="stack">
        <Notice kind="warn" icon={Send}>Faz 3 önizlemesi: şimdilik örnek verilerle gösteriliyor. Hiçbir şey gerçekten gönderilmez.</Notice>
        <div className="chips" role="group" aria-label="Taslak türü">
          {TABS.map(([k, l, Icon]) => <button key={k} className="chip" aria-pressed={type === k} onClick={() => { setType(k); setSel(new Set()); }}><Icon size={18} aria-hidden="true" />{l}</button>)}
        </div>
        {loading && !data ? <Loading rows={3} /> : error ? <ErrorBox error={error} onRetry={reload} /> : rows.length === 0 ? (
          <Empty icon={Send} title="Onay bekleyen taslak yok">Puanı eşiğin üstündeki ilanlar için hazırlanan taslaklar burada birikir.</Empty>
        ) : (
          <>
            <label className="row" style={{ minHeight: 44 }}>
              <input type="checkbox" checked={all} onChange={() => setSel(all ? new Set() : new Set(rows.map((r) => r.id)))} style={{ width: 24, height: 24 }} />
              <span className="small">Tümünü seç ({rows.length})</span>
            </label>
            <ul className="stack two-col" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {rows.map((r) => (
                <li key={r.id} className="card stack" style={{ gap: 8 }}>
                  <div className="row" style={{ alignItems: 'flex-start' }}>
                    <label className="row grow" style={{ alignItems: 'flex-start', minHeight: 44 }}>
                      <input type="checkbox" checked={sel.has(r.id)} onChange={() => toggle(r.id)} style={{ width: 24, height: 24, marginTop: 2 }} />
                      <span className="grow"><span className="card-title">{r.company}</span><br /><span className="small muted">{r.to}</span></span>
                    </label>
                    <button className="btn btn-ghost icon-btn" onClick={() => setEdit({ ...r })} aria-label={`${r.company} taslağını düzenle`}><Pencil size={20} aria-hidden="true" /></button>
                    <button className="btn btn-ghost icon-btn" onClick={() => remove(r)} aria-label={`${r.company} taslağını sil`}><Trash2 size={20} aria-hidden="true" /></button>
                  </div>
                  {r.subject && <div className="small" style={{ fontWeight: 600 }}>{r.subject}</div>}
                  <p className="small muted clamp2" style={{ whiteSpace: 'pre-line' }}>{r.body}</p>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
      {chosen.length > 0 && (
        <div className="sticky-bar"><button className="btn btn-primary" onClick={() => setConfirm(true)}><Send size={20} aria-hidden="true" />Onayla ve gönder ({chosen.length})</button></div>
      )}
      {confirm && (
        <ConfirmSheet title="Seçilenleri onayla ve gönder" confirmLabel={`Onayla ve gönder (${chosen.length})`} busy={busy} onConfirm={approve} onClose={() => setConfirm(false)}
          text={`${chosen.length} taslak sırayla ve günlük limite uyarak gönderilecek. Gönderilen bir mesaj geri alınamaz.`} />
      )}
      {edit && (
        <Sheet title="Taslağı düzenle" onClose={() => setEdit(null)}>
          {edit.type === 'email' && (
            <div className="field"><label htmlFor="q-sub">Konu</label><input id="q-sub" className="input" value={edit.subject} onChange={(e) => setEdit({ ...edit, subject: e.target.value })} /></div>
          )}
          <div className="field"><label htmlFor="q-body">Metin</label><textarea id="q-body" className="textarea" value={edit.body} onChange={(e) => setEdit({ ...edit, body: e.target.value })} /></div>
          <button className="btn btn-primary" onClick={saveEdit}>Kaydet</button>
        </Sheet>
      )}
    </div>
  );
}
