import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { ArrowLeft, CornerDownLeft, Delete, HandMetal, MoveVertical, Send, X } from 'lucide-react';
import { USE_MOCKS, api, liveUrl } from '../lib/api.js';

// Sahte kare: form doldurulmuş, "Başvur" butonu görünür halde (otomasyon son adımda durmuş).
const SAMPLE = `data:image/svg+xml;utf8,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" width="390" height="700" viewBox="0 0 390 700">
<rect width="390" height="700" fill="#fff"/><rect width="390" height="56" fill="#0a66c2"/>
<text x="16" y="35" font-family="sans-serif" font-size="18" fill="#fff" font-weight="700">Örnek Yazılım A.Ş. | Kariyer</text>
<text x="16" y="100" font-family="sans-serif" font-size="20" font-weight="700" fill="#111">Junior Backend Geliştirici</text>
<text x="16" y="140" font-family="sans-serif" font-size="13" fill="#555">Ad Soyad</text><rect x="16" y="150" width="358" height="44" rx="6" fill="#f1f5f9" stroke="#cbd5e1"/><text x="28" y="178" font-family="sans-serif" font-size="15" fill="#111">Deneme Kişi</text>
<text x="16" y="224" font-family="sans-serif" font-size="13" fill="#555">E-posta</text><rect x="16" y="234" width="358" height="44" rx="6" fill="#f1f5f9" stroke="#cbd5e1"/><text x="28" y="262" font-family="sans-serif" font-size="15" fill="#111">deneme@ornek.example</text>
<text x="16" y="308" font-family="sans-serif" font-size="13" fill="#555">Neden bu pozisyon?</text><rect x="16" y="318" width="358" height="120" rx="6" fill="#f1f5f9" stroke="#cbd5e1"/><text x="28" y="346" font-family="sans-serif" font-size="14" fill="#111">API geliştirme deneyimim var...</text>
<text x="16" y="476" font-family="sans-serif" font-size="13" fill="#555">Şifre alanı otomasyonla doldurulmaz</text><rect x="16" y="486" width="358" height="44" rx="6" fill="#fff" stroke="#f59e0b" stroke-dasharray="5"/>
<rect x="16" y="580" width="358" height="52" rx="26" fill="#0a66c2"/><text x="195" y="613" text-anchor="middle" font-family="sans-serif" font-size="17" font-weight="700" fill="#fff">Başvur</text></svg>`)}`;

const STATE_TEXT = {
  starting: 'Tarayıcı açılıyor', filling: 'Form dolduruluyor', ready: 'Form hazır', needs_user: 'Kontrol sende',
  waiting_user: 'Giriş bekleniyor', applied: 'Başvuru kaydedildi', closed: 'Oturum kapandı', error: 'Hata',
};

export default function Live() {
  const { id } = useParams();
  const nav = useNavigate();
  const [src, setSrc] = useState(USE_MOCKS || id === 'ornek' ? SAMPLE : '');
  const [kind, setKind] = useState(USE_MOCKS || id === 'ornek' ? 'apply' : '');
  const [dots, setDots] = useState([]);
  const [text, setText] = useState('');
  const [status, setStatus] = useState(USE_MOCKS ? 'Örnek görüntü (Faz 3 önizlemesi)' : 'Bağlanıyor…');
  const wsRef = useRef(null);
  const stageRef = useRef(null);
  const objUrl = useRef(null);

  useEffect(() => {
    if (USE_MOCKS || id === 'ornek') { return undefined; }
    let ws;
    let gone = false;
    function open() {
    try { ws = new WebSocket(liveUrl(id)); } catch { return; }
    wsRef.current = ws;
    ws.binaryType = 'blob';
    ws.onopen = () => setStatus('Canlı');
    ws.onclose = (ev) => setStatus(ev.code === 4404 ? 'Oturum bulunamadı ya da kapandı.' : ev.code === 4401 ? 'Giriş gerekli.' : 'Bağlantı kapandı');
    ws.onerror = () => setStatus('Canlı görünüme bağlanılamadı.');
    ws.onmessage = (ev) => {
      if (typeof ev.data === 'string') {
        try {
          const m = JSON.parse(ev.data);
          if (m.type === 'state') setStatus(STATE_TEXT[m.state] ? `${STATE_TEXT[m.state]}${m.reason ? ` · ${m.reason}` : ''}` : (m.reason || m.state));
        } catch { /* yok say */ }
        return;
      }
      const u = URL.createObjectURL(ev.data);
      if (objUrl.current) URL.revokeObjectURL(objUrl.current);
      objUrl.current = u;
      setSrc(u);
    };
    }
    // Önce oturumu doğrula: yoksa WebSocket'i hiç açma (403/konsol hatası olmasın).
    api.live.info(id).then((i) => { if (gone) return; if (i?.kind) setKind(i.kind); open(); })
      .catch((e) => { if (!gone) setStatus(e?.status === 404 ? 'Oturum bulunamadı ya da kapandı.' : (e?.message || 'Canlı görünüme bağlanılamadı.')); });
    return () => { gone = true; ws?.close(); if (objUrl.current) URL.revokeObjectURL(objUrl.current); };
  }, [id]);

  async function closeSession() {
    if (!window.confirm('Canlı oturum kapatılsın mı? Tarayıcı kapanır.')) return;
    try { if (!USE_MOCKS && id !== 'ornek') await api.live.close(id); } catch { /* zaten kapalı */ }
    nav(-1);
  }

  const send = (msg) => { const ws = wsRef.current; if (ws && ws.readyState === 1) ws.send(JSON.stringify(msg)); };

  function onTap(e) {
    const r = e.currentTarget.getBoundingClientRect();
    const x = e.clientX - r.left; const y = e.clientY - r.top;
    const d = { id: Math.random(), x, y };
    setDots((l) => [...l, d]);
    setTimeout(() => setDots((l) => l.filter((q) => q.id !== d.id)), 500);
    const el = e.currentTarget.querySelector('img'); if (!el) return;
    const img = el.getBoundingClientRect();
    send({ type: 'tap', x: (e.clientX - img.left) / img.width, y: (e.clientY - img.top) / img.height });
  }
  function onWheel(e) { send({ type: 'scroll', dy: e.deltaY }); }

  return (
    <div className="live">
      {kind && <div className="live-warn" role="alert">
        <HandMetal size={22} aria-hidden="true" />
        {kind === 'login'
          ? <div><strong>Giriş yap.</strong> Google/Apple ile giriş bu tarayıcıda çalışmaz, e-posta ve şifre kullan. Bitince oturumu kapat.</div>
          : <div><strong>“Başvur”a sen bas.</strong> Otomasyon son adımda durdu, göndermeyi yalnızca sen yaparsın.</div>}
      </div>}
      <p className="tiny" style={{ background: '#111a19', padding: '4px 16px', margin: 0 }} role="status">{status}</p>
      <div className="live-stage" ref={stageRef} onClick={onTap} onWheel={onWheel}>
        {src ? <img src={src} alt="Sunucudaki tarayıcının canlı görüntüsü" draggable="false" /> : <p className="muted small" style={{ padding: 24 }}>{status}</p>}
        {dots.map((d) => <span key={d.id} className="tap-dot" style={{ left: d.x, top: d.y }} />)}
      </div>
      <div className="live-bar" role="group" aria-label="Tuşlar">
        <button className="btn btn-sm" onClick={() => send({ type: 'key', key: 'Tab' })}>Tab</button>
        <button className="btn btn-sm" onClick={() => send({ type: 'key', key: 'Enter' })} aria-label="Enter"><CornerDownLeft size={18} aria-hidden="true" />Enter</button>
        <button className="btn btn-sm" onClick={() => send({ type: 'key', key: 'Backspace' })} aria-label="Sil"><Delete size={18} aria-hidden="true" />Sil</button>
        <button className="btn btn-sm" onClick={() => send({ type: 'key', key: 'Escape' })}>Esc</button>
        <button className="btn btn-sm" onClick={() => send({ type: 'scroll', dy: 400 })}>Aşağı</button>
        <button className="btn icon-btn" onClick={closeSession} aria-label="Oturumu kapat"><X size={20} aria-hidden="true" /></button>
      </div>
      <div className="live-bar">
        <button className="btn icon-btn" onClick={() => nav(-1)} aria-label="Geri dön"><ArrowLeft size={22} aria-hidden="true" /></button>
        <button className="btn icon-btn" onClick={() => send({ type: 'scroll', dy: -300 })} aria-label="Yukarı kaydır"><MoveVertical size={22} aria-hidden="true" /></button>
        <form className="row grow" onSubmit={(e) => { e.preventDefault(); if (text) send({ type: 'text', value: text }); setText(''); }}>
          <label className="sr-only" htmlFor="live-text">Tarayıcıya yazılacak metin</label>
          <input id="live-text" className="input grow" type="password" value={text} onChange={(e) => setText(e.target.value)} placeholder="Yazmak için (gizli)…" autoComplete="off" />
          <button className="btn icon-btn" aria-label="Metni gönder"><Send size={22} aria-hidden="true" /></button>
        </form>
      </div>
    </div>
  );
}
