import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Bell, BellOff, Inbox, Download, FileText, LogOut, Save, Trash2, Upload } from 'lucide-react';
import { api, setToken } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { clearCvCache, listCachedCvs, setCacheLimit } from '../lib/cvCache.js';
import { currentSubscription, disablePush, enablePush, pushSupport } from '../lib/push.js';
import { ErrorBox, Field, Loading, Notice, PageHead, Spinner } from '../components/ui.jsx';
import { fmtSize } from '../lib/format.js';

const NUM = [
  ['ai_eval_threshold', 'Yapay zeka değerlendirme eşiği', 'Bu ATS puanının üstündeki ilanlar yapay zekaya gider.', 0, 100],
  ['outreach_threshold', 'Outreach eşiği', 'Yapay zeka puanı bunun üstündeki ilanlar için İK mail ve davet taslağı hazırlanır.', 0, 100],
  ['daily_invite_limit', 'Günlük LinkedIn daveti sınırı', '', 0, 100],
  ['daily_email_limit', 'Günlük mail sınırı', '', 0, 100],
  ['cv_retention_days', 'CV saklama süresi (gün)', 'Gönderilmemiş paketlerin CV’leri bu süreden sonra silinir. Varsayılan 30.', 1, 365],
  ['phone_cv_cache', 'Telefonda tutulacak CV sayısı', 'Son indirilen PDF’ler cihazda saklanır, yenisi gelince en eskisi silinir.', 1, 50],
];

export default function Settings() {
  const nav = useNavigate();
  const toast = useToast();
  const { data, error, loading, reload } = useAsync(api.settings.get, []);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState('');
  const [cached, setCached] = useState(listCachedCvs());
  const inbox = useAsync(api.outreach.inbox, []);
  const [push, setPush] = useState({ on: false, support: pushSupport() });

  useEffect(() => { if (data) setForm({ ...data }); }, [data]);
  useEffect(() => { currentSubscription().then((s) => setPush((p) => ({ ...p, on: !!s }))).catch(() => {}); }, []);

  async function save(e) {
    e.preventDefault();
    setBusy('save');
    try {
      const payload = {};
      NUM.forEach(([k]) => { payload[k] = Number(form[k]); });
      await api.settings.put(payload);
      setCacheLimit(payload.phone_cv_cache);
      toast('Ayarlar kaydedildi.'); reload();
    } catch (er) { toast(er.message, 'err'); } finally { setBusy(''); }
  }
  async function exportAll() {
    setBusy('exp');
    try {
      const blob = await api.exportUrl();
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob); a.download = `techpark-hunter-yedek-${new Date().toISOString().slice(0, 10)}.zip`; a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    } catch (er) { toast(er.message, 'err'); } finally { setBusy(''); }
  }
  async function importZip(e) {
    const f = e.target.files?.[0];
    if (!f) return;
    setBusy('imp');
    try { await api.importZip(f); toast('İçe aktarma tamamlandı.'); reload(); } catch (er) { toast(er.message, 'err'); } finally { setBusy(''); e.target.value = ''; }
  }
  async function togglePush() {
    setBusy('push');
    try {
      if (push.on) { await disablePush(); setPush((p) => ({ ...p, on: false })); toast('Bildirimler kapatıldı.'); }
      else { await enablePush(); setPush((p) => ({ ...p, on: true })); toast('Bildirimler açıldı.'); }
    } catch (er) { toast(er.message, 'err'); } finally { setBusy(''); }
  }
  async function checkInbox() {
    setBusy('inbox');
    try { await api.outreach.checkInbox(); toast('Gelen kutusu kontrol edildi.'); inbox.reload(); } catch (er) { toast(er.message, 'err'); } finally { setBusy(''); }
  }
  async function logout() {
    try { await api.auth.logout(); } catch { /* token zaten geçersiz olabilir */ }
    setToken(null); nav('/giris', { replace: true });
  }

  return (
    <div className="page">
      <PageHead title="Ayarlar" />
      {loading && !form ? <Loading rows={3} /> : error ? <ErrorBox error={error} onRetry={reload} /> : form && (
        <div className="stack">
          <form className="card stack" onSubmit={save}>
            {NUM.map(([k, label, hint, min, max]) => (
              <Field key={k} id={k} label={label} hint={hint}>
                <input id={k} className="input" type="number" inputMode="numeric" min={min} max={max} value={form[k] ?? ''} aria-describedby={hint ? `${k}-hint` : undefined}
                  onChange={(e) => setForm({ ...form, [k]: e.target.value })} required />
              </Field>
            ))}
            <button className="btn btn-primary" disabled={busy === 'save'}>{busy === 'save' ? <Spinner /> : <Save size={20} aria-hidden="true" />}Kaydet</button>
          </form>

          <h2 className="section-title">Bildirimler</h2>
          <div className="card stack">
            {!push.support.ok ? <Notice kind="warn">{push.support.reason}</Notice> : (
              <>
                <p className="small muted">Yeni ilan, onay bekleyen taslak ve “Başvur’a bas” anı için telefona bildirim gönderilir.</p>
                <button className="btn" onClick={togglePush} disabled={busy === 'push'}>{busy === 'push' ? <Spinner /> : push.on ? <BellOff size={20} aria-hidden="true" /> : <Bell size={20} aria-hidden="true" />}{push.on ? 'Bildirimleri kapat' : 'Bildirimleri aç'}</button>
              </>
            )}
          </div>

          <h2 className="section-title">Gelen kutusu takibi</h2>
          <div className="card stack">
            {inbox.data && !inbox.data.configured ? <Notice kind="warn">Gmail adresi ve uygulama şifresi tanımlı değil. Kaynaklar ya da Sırlar bölümünden ekleyin.</Notice> : inbox.data && (
              <p className="small muted">
                {inbox.data.checked_at ? `Son kontrol: ${new Date(inbox.data.checked_at).toLocaleString('tr-TR')}. ` : 'Henüz kontrol edilmedi. '}
                {inbox.data.ok ? `Cevap ${inbox.data.replies ?? 0}, geri dönen ${inbox.data.bounces ?? 0}, otomatik yanıt ${inbox.data.auto_replies ?? 0}.` : inbox.data.error}
              </p>
            )}
            <p className="small muted">Gönderdiğiniz adreslerden gelen cevaplar, geri dönen mailler ve otomatik yanıtlar 15 dakikada bir ayrıştırılır; cevapta bildirim gelir.</p>
            <button className="btn" onClick={checkInbox} disabled={busy === 'inbox'}>{busy === 'inbox' ? <Spinner /> : <Inbox size={20} aria-hidden="true" />}Şimdi kontrol et</button>
          </div>

          <h2 className="section-title">Telefondaki CV önbelleği</h2>
          <div className="card stack">
            {cached.length === 0 ? <p className="small muted">Önbellekte CV yok.</p> : cached.map((c) => (
              <div key={c.id} className="list-item"><FileText size={20} aria-hidden="true" /><span className="grow small">{c.name}</span><span className="tiny muted">{fmtSize(c.size)}</span></div>
            ))}
            {cached.length > 0 && <button className="btn btn-danger" onClick={async () => { await clearCvCache(); setCached([]); toast('Önbellek temizlendi.'); }}><Trash2 size={20} aria-hidden="true" />Önbelleği temizle</button>}
          </div>

          <h2 className="section-title">Yedek</h2>
          <div className="card stack">
            <p className="small muted">Hayat Belgesi, Arama Profili, ayarlar ve başvuru geçmişi. Şifre ve API anahtarları dosyaya girmez.</p>
            <button className="btn" onClick={exportAll} disabled={busy === 'exp'}>{busy === 'exp' ? <Spinner /> : <Download size={20} aria-hidden="true" />}Dışa aktar (.zip)</button>
            <label className="btn" style={{ cursor: 'pointer' }}>{busy === 'imp' ? <Spinner /> : <Upload size={20} aria-hidden="true" />}İçe aktar (.zip)
              <input type="file" accept=".zip,application/zip" className="sr-only" onChange={importZip} /></label>
          </div>

          <button className="btn btn-danger btn-block" onClick={logout} style={{ marginTop: 12 }}><LogOut size={20} aria-hidden="true" />Çıkış yap</button>
        </div>
      )}
    </div>
  );
}
