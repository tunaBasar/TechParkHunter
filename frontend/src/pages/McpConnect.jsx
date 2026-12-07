import { useState } from 'react';
import { Copy, ShieldCheck, Unplug } from 'lucide-react';
import { API_BASE, api } from '../lib/api.js';
import { useAsync, useToast } from '../lib/hooks.js';
import { ConfirmSheet, Empty, ErrorBox, Loading, Notice, PageHead } from '../components/ui.jsx';

const STEPS = [
  'claude.ai ya da telefondaki Claude uygulamasında Settings > Connectors sayfasını aç.',
  '“Add custom connector” de, adı “TechPark Hunter” yaz.',
  'Aşağıdaki bağlayıcı adresini yapıştır, ekle. OAuth alanlarını boş bırak (otomatik kayıt).',
  'Açılan sayfada uygulama şifreni gir ve “İzin ver”e bas.',
];

const when = (s) => (s ? new Date(s * 1000).toLocaleString('tr-TR', { dateStyle: 'medium', timeStyle: 'short' }) : 'henüz yok');

export default function McpConnect() {
  const toast = useToast();
  const info = useAsync(api.mcp.info, []);
  const clients = useAsync(api.mcp.clients, []);
  const [target, setTarget] = useState(null);
  const [busy, setBusy] = useState(false);
  const url = info.data ? (info.data.configured ? info.data.url : `${API_BASE || window.location.origin}/mcp`) : '';
  const https = url.startsWith('https://');

  async function copy() {
    try { await navigator.clipboard.writeText(url); toast('Adres kopyalandı.'); } catch { toast('Kopyalanamadı, adresi elle seç.', 'err'); }
  }
  async function revoke() {
    setBusy(true);
    try { await api.mcp.revoke(target.client_id); toast('Erişim iptal edildi.'); setTarget(null); clients.reload(); } catch (e) { toast(e.message, 'err'); } finally { setBusy(false); }
  }

  return (
    <div className="page">
      <PageHead title="Claude bağlayıcısı" back="/menu" />
      <div className="stack">
        <p className="muted">Claude'dan ilanlarına, başvuru geçmişine ve Arama Profiline bakabilir, taslak hazırlatabilirsin. Mail ve mesajlar yine yalnızca Onay ekranından gider.</p>
        {info.loading && !info.data ? <Loading rows={2} /> : info.error ? <ErrorBox error={info.error} onRetry={info.reload} /> : (
          <>
            {!https && <Notice kind="warn">Adres HTTPS değil. claude.ai yalnızca HTTPS bağlayıcıları kabul eder. Sunucuda MCP_PUBLIC_URL ayarını https adresinle doldur (README, MCP bölümü).</Notice>}
            <div className="card stack">
              <div className="card-title">Bağlayıcı adresi</div>
              <div className="row">
                <input className="input grow" readOnly value={url} aria-label="Bağlayıcı adresi" onFocus={(e) => e.target.select()} />
                <button className="btn" onClick={copy} aria-label="Adresi kopyala"><Copy size={18} aria-hidden="true" />Kopyala</button>
              </div>
            </div>

            <h2 className="section-title">claude.ai'ye ekleme</h2>
            <ol className="card stack" style={{ margin: 0, paddingLeft: 32 }}>
              {STEPS.map((s) => <li key={s}>{s}</li>)}
            </ol>

            <h2 className="section-title">Bağlı istemciler</h2>
            {clients.loading && !clients.data ? <Loading rows={1} /> : clients.error ? <ErrorBox error={clients.error} onRetry={clients.reload} /> : (clients.data || []).length === 0 ? (
              <Empty icon={Unplug} title="Bağlı istemci yok">Claude'u bağlayınca burada görünür.</Empty>
            ) : (
              <ul className="stack" style={{ listStyle: 'none', padding: 0, margin: 0 }}>
                {clients.data.map((c) => (
                  <li key={c.client_id} className="card row">
                    <div className="grow">
                      <div className="card-title">{c.name}</div>
                      <div className="tiny muted">Bağlandı: {when(c.connected_at)} · Son kullanım: {when(c.last_used_at)}</div>
                    </div>
                    <button className="btn btn-sm btn-danger" onClick={() => setTarget(c)}>İptal et</button>
                  </li>
                ))}
              </ul>
            )}

            <div className="card stack">
              <div className="row"><ShieldCheck size={20} aria-hidden="true" /><div className="card-title">Güvenlik sınırları</div></div>
              <p className="tiny muted" style={{ margin: 0 }}>Claude bu bağlayıcıyla mail/davet gönderemez, onay veremez, forma dolduramaz, “başvuruldu” işaretleyemez, sırlara ve sağlayıcı anahtarlarına erişemez, ayarlardaki limitleri değiştiremez. Hayat Belgesine doğrudan yazamaz, yalnızca onayına düşen öneri bırakır.</p>
              {info.data?.tools && <p className="tiny muted" style={{ margin: 0 }}>Açık araçlar: {info.data.tools.join(', ')}</p>}
            </div>
          </>
        )}
      </div>
      {target && <ConfirmSheet title="Erişim iptal edilsin mi?" text={`“${target.name}” bağlantısı hemen kesilir. Yeniden bağlamak için Claude'da bağlayıcıyı tekrar yetkilendirmen gerekir.`} confirmLabel="Erişimi iptal et" busy={busy} onConfirm={revoke} onClose={() => setTarget(null)} />}
    </div>
  );
}
