import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertTriangle, Eye, ExternalLink, Mail, Paperclip, Pencil, Send, Trash2, Undo2, UserPlus } from 'lucide-react';
import { api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { ConfirmSheet, Empty, ErrorBox, Loading, Notice, PageHead, Sheet, Switch } from '../components/ui.jsx';

const TABS = [['email', 'Mail', Mail], ['linkedin_invite', 'LinkedIn daveti', UserPlus]];
const NOTE_LIMIT = 300;
const STATUS = {
  approved: ['Sırada', 'pill-info'],
  sending: ['Gönderiliyor', 'pill-info'],
  failed: ['Hata', 'pill-danger'],
};

function until(iso) {
  try { return new Date(iso).toLocaleString('tr-TR', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }); } catch { return ''; }
}

export default function Queue() {
  const toast = useToast();
  const [type, setType] = useState('email');
  const { data, error, loading, reload } = useAsync(() => api.queue.list(type), [type]);
  const prog = useAsync(api.queue.progress, []);
  const [sel, setSel] = useState(new Set());
  const [edit, setEdit] = useState(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  const p = prog.data;
  const active = p && (p.queued > 0 || p.running);
  useEffect(() => {
    if (!active) return undefined;
    const t = setInterval(() => { prog.reload(); reload(); }, 5000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  const rows = data || [];
  const drafts = rows.filter((r) => r.status === 'draft' || r.status === 'failed');
  const chosen = drafts.filter((r) => sel.has(r.id));
  const toggle = (id) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const all = drafts.length > 0 && chosen.length === drafts.length;
  const lim = p?.limits?.[type];
  const refresh = () => { reload(); prog.reload(); };

  async function approve() {
    setBusy(true);
    try {
      const res = await api.queue.approve(chosen.map((r) => r.id));
      const bad = res.rejected || [];
      if (res.queued) toast(`${res.queued} taslak gönderim sırasına alındı. Limitli ve aralıklı gönderilir.`);
      if (bad.length) toast(`${bad.length} taslak onaylanmadı: ${bad[0].reason}`, 'err');
      setSel(new Set()); setConfirm(false); refresh();
    } catch (e) { toast(e.message, 'err'); } finally { setBusy(false); }
  }
  async function saveEdit() {
    const patch = type === 'email' ? { subject: edit.subject, body: edit.body, to_addr: edit.to_addr } : { body: edit.body, without_note: edit.without_note };
    try { await api.queue.patch(edit.id, patch); setEdit(null); refresh(); } catch (e) { toast(e.message, 'err'); }
  }
  async function remove(r) {
    try { await api.queue.remove(r.id); setSel((s) => { const n = new Set(s); n.delete(r.id); return n; }); refresh(); } catch (e) { toast(e.message, 'err'); }
  }
  async function unapprove(r) {
    try { await api.queue.patch(r.id, { status: 'draft' }); refresh(); } catch (e) { toast(e.message, 'err'); }
  }
  async function resume() {
    try { await api.queue.resumeLinkedin(); toast('LinkedIn gönderimi yeniden açıldı.'); refresh(); } catch (e) { toast(e.message, 'err'); }
  }

  return (
    <div className="page" style={{ paddingBottom: chosen.length ? 96 : 0 }}>
      <PageHead title="Onay kuyruğu">
        <Link to="/canli/ornek" className="btn btn-sm"><Eye size={18} aria-hidden="true" />Canlı görünüm</Link>
      </PageHead>
      <div className="stack">
        {p?.linkedin_pause && (
          <Notice kind="err" icon={AlertTriangle}>
            <strong>LinkedIn gönderimi durduruldu.</strong> {p.linkedin_pause.message} Bekleyen davetler {until(p.linkedin_pause.until)} tarihine kadar beklemede.
            <div style={{ marginTop: 8 }}><button className="btn btn-sm" onClick={resume}>Hesabı kontrol ettim, devam et</button></div>
          </Notice>
        )}
        {p?.login_wall && !p?.linkedin_pause && <Notice kind="warn" icon={AlertTriangle}>LinkedIn oturumu kapalı. İK araması ve davetler için Kaynaklar'dan giriş yapın.</Notice>}
        {p?.note_quota_exhausted && type === 'linkedin_invite' && (
          <Notice kind="warn" icon={AlertTriangle}>Ücretsiz LinkedIn hesabında not hakkı bitmiş görünüyor. Davetleri notsuz göndermek için taslakta "Notsuz gönder"i açın.</Notice>
        )}
        {active && p.total > 0 && (
          <div className="card stack" style={{ gap: 6 }} role="status">
            <div className="small"><strong>Gönderim sürüyor:</strong> {p.sent} / {p.total}</div>
            <progress value={p.sent} max={p.total} style={{ width: '100%' }} aria-label="Gönderim ilerlemesi" />
            <div className="tiny muted">Mesajlar birkaç dakika arayla ve günlük sınıra uyarak gider; sınır dolunca kalanlar yarına kalır.</div>
          </div>
        )}
        <div className="chips" role="group" aria-label="Taslak türü">
          {TABS.map(([k, l, Icon]) => <button key={k} className="chip" aria-pressed={type === k} onClick={() => { setType(k); setSel(new Set()); }}><Icon size={18} aria-hidden="true" />{l}</button>)}
        </div>
        {lim && <div className="small muted">Bugün: {lim.sent} / {lim.limit} gönderildi{lim.remaining === 0 ? '. Günlük sınır doldu, kalanlar yarın gider.' : `, ${lim.remaining} hak kaldı.`}</div>}
        {loading && !data ? <Loading rows={3} /> : error ? <ErrorBox error={error} onRetry={refresh} /> : rows.length === 0 ? (
          <Empty icon={Send} title="Onay bekleyen taslak yok">Puanı eşiğin üstündeki ilanlar için hazırlanan taslaklar burada birikir.</Empty>
        ) : (
          <>
            {drafts.length > 0 && (
              <label className="row" style={{ minHeight: 44 }}>
                <input type="checkbox" checked={all} onChange={() => setSel(all ? new Set() : new Set(drafts.map((r) => r.id)))} style={{ width: 24, height: 24 }} />
                <span className="small">Tümünü seç ({drafts.length})</span>
              </label>
            )}
            <ul className="stack two-col" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
              {rows.map((r) => {
                const editable = r.status === 'draft' || r.status === 'failed';
                const st = STATUS[r.status];
                return (
                  <li key={r.id} className="card stack" style={{ gap: 8 }}>
                    <div className="row" style={{ alignItems: 'flex-start' }}>
                      <label className="row grow" style={{ alignItems: 'flex-start', minHeight: 44 }}>
                        {editable ? <input type="checkbox" checked={sel.has(r.id)} onChange={() => toggle(r.id)} style={{ width: 24, height: 24, marginTop: 2 }} aria-label={`${r.company} taslağını seç`} /> : <span style={{ width: 24 }} />}
                        <span className="grow"><span className="card-title">{r.company}</span><br /><span className="small muted">{r.to}</span></span>
                      </label>
                      {st && <span className={`pill ${st[1]}`}>{st[0]}</span>}
                      {editable && <button className="btn btn-ghost icon-btn" onClick={() => setEdit({ ...r })} aria-label={`${r.company} taslağını düzenle`}><Pencil size={20} aria-hidden="true" /></button>}
                      {r.status === 'approved' && <button className="btn btn-ghost icon-btn" onClick={() => unapprove(r)} aria-label={`${r.company} onayını geri al`}><Undo2 size={20} aria-hidden="true" /></button>}
                      {r.status !== 'sending' && <button className="btn btn-ghost icon-btn" onClick={() => remove(r)} aria-label={`${r.company} taslağını sil`}><Trash2 size={20} aria-hidden="true" /></button>}
                    </div>
                    {r.job_title && <div className="tiny muted">İlan: {r.job_title}</div>}
                    {r.subject && <div className="small" style={{ fontWeight: 600 }}>{r.subject}</div>}
                    <p className="small muted clamp2" style={{ whiteSpace: 'pre-line' }}>{r.body || (r.type === 'linkedin_invite' ? 'Notsuz davet' : '')}</p>
                    <div className="row small muted" style={{ flexWrap: 'wrap', gap: 12 }}>
                      {r.attachment_name && <span><Paperclip size={14} aria-hidden="true" /> {r.attachment_name}</span>}
                      {r.profile_url && <a href={r.profile_url} target="_blank" rel="noreferrer"><ExternalLink size={14} aria-hidden="true" /> Profil</a>}
                      {r.type === 'linkedin_invite' && r.without_note && <span>Notsuz gönderilecek</span>}
                    </div>
                    {r.error && <div className="small" style={{ color: 'var(--danger)' }}>{r.error}</div>}
                    {(r.warnings || []).map((w) => <div key={w} className="small" style={{ color: 'var(--maybe)' }}><AlertTriangle size={14} aria-hidden="true" /> {w}</div>)}
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>
      {chosen.length > 0 && (
        <div className="sticky-bar"><button className="btn btn-primary" onClick={() => setConfirm(true)}><Send size={20} aria-hidden="true" />Onayla ve gönder ({chosen.length})</button></div>
      )}
      {confirm && (
        <ConfirmSheet title="Seçilenleri onayla ve gönder" confirmLabel={`Onayla ve gönder (${chosen.length})`} busy={busy} onConfirm={approve} onClose={() => setConfirm(false)}
          text={`${chosen.length} taslak sırayla, birkaç dakika arayla ve günlük sınıra uyarak gönderilecek. Gönderilen bir mesaj geri alınamaz.`} />
      )}
      {edit && (
        <Sheet title="Taslağı düzenle" onClose={() => setEdit(null)}>
          {edit.type === 'email' && (
            <>
              <div className="field"><label htmlFor="q-to">Alıcı</label><input id="q-to" className="input" type="email" value={edit.to_addr || ''} onChange={(e) => setEdit({ ...edit, to_addr: e.target.value })} /></div>
              <div className="field"><label htmlFor="q-sub">Konu</label><input id="q-sub" className="input" value={edit.subject || ''} onChange={(e) => setEdit({ ...edit, subject: e.target.value })} /></div>
            </>
          )}
          <div className="field">
            <label htmlFor="q-body">{edit.type === 'email' ? 'Metin' : 'Bağlantı notu'}</label>
            <textarea id="q-body" className="textarea" value={edit.body || ''} maxLength={edit.type === 'email' ? undefined : NOTE_LIMIT} onChange={(e) => setEdit({ ...edit, body: e.target.value })} />
            {edit.type !== 'email' && <div className="tiny muted">{(edit.body || '').length} / {NOTE_LIMIT}</div>}
          </div>
          {edit.type === 'linkedin_invite' && (
            <div className="row"><Switch checked={!!edit.without_note} onChange={(v) => setEdit({ ...edit, without_note: v })} label="Notsuz gönder" /><span className="small">Notsuz gönder (ücretsiz hesapta not hakkı bittiyse)</span></div>
          )}
          <button className="btn btn-primary" onClick={saveEdit}>Kaydet</button>
        </Sheet>
      )}
    </div>
  );
}
