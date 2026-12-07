import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Sparkles } from 'lucide-react';
import { api, getToken, setToken } from '../lib/api.js';
import { Field, Notice, Spinner } from '../components/ui.jsx';

export default function Login() {
  const nav = useNavigate();
  const [initialized, setInitialized] = useState(null);
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [code, setCode] = useState('');
  const [codeReq, setCodeReq] = useState(false);
  const [err, setErr] = useState('');
  const [fieldErr, setFieldErr] = useState('');
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (getToken()) { nav('/', { replace: true }); return; }
    api.auth.status().then((s) => { setInitialized(s.initialized); setCodeReq(!!s.setup_code_required); }).catch((e) => { setErr(e.message); setInitialized(true); });
  }, [nav]);

  const setup = initialized === false;

  async function submit(e) {
    e.preventDefault();
    setErr(''); setFieldErr('');
    if (setup) {
      if (pw.length < 10) return setFieldErr('Şifre en az 10 karakter olmalı.');
      if (pw !== pw2) return setFieldErr('İki şifre aynı değil.');
    }
    setBusy(true);
    try {
      const r = setup ? await api.auth.setup(pw, code.trim()) : await api.auth.login(pw);
      setToken(r.token);
      nav(setup ? '/kurulum' : '/', { replace: true });
    } catch (e2) {
      setErr(e2.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-wrap">
      <form className="card auth-card stack" onSubmit={submit} style={{ padding: 24 }}>
        <div className="row" style={{ gap: 14 }}>
          <span className="logo"><Sparkles size={28} aria-hidden="true" /></span>
          <div>
            <h1>TechPark Hunter</h1>
            <p className="muted small">{setup ? 'İlk kurulum: kendine bir şifre oluştur.' : 'Devam etmek için giriş yap.'}</p>
          </div>
        </div>
        {initialized === null ? <Spinner /> : (
          <>
            <Field label={setup ? 'Yeni şifre' : 'Şifre'} id="pw" error={setup ? fieldErr : ''}
              hint={setup ? 'En az 10 karakter. Parola yöneticinle kaydedebilirsin.' : undefined}>
              <input id="pw" className="input" type="password" value={pw} onChange={(e) => setPw(e.target.value)}
                autoComplete={setup ? 'new-password' : 'current-password'} required autoFocus
                aria-invalid={!!fieldErr} aria-describedby={setup ? 'pw-hint pw-err' : undefined} />
            </Field>
            {setup && (
              <Field label="Şifre (tekrar)" id="pw2">
                <input id="pw2" className="input" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" required />
              </Field>
            )}
            {setup && codeReq && (
              <Field label="Kurulum kodu" id="code" hint="Kodu sunucu kurulum çıktısında bulursun (data/setup_code.txt dosyasında ya da log’da).">
                <input id="code" className="input" value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" autoCapitalize="off" spellCheck="false" required />
              </Field>
            )}
            {err && <Notice kind="err">{err}</Notice>}
            <button className="btn btn-primary btn-block" disabled={busy}>{busy && <Spinner />}{setup ? 'Şifreyi oluştur' : 'Giriş yap'}</button>
          </>
        )}
        {USE_MOCK_HINT && <p className="tiny muted">Örnek veri modu: herhangi bir şifre çalışır.</p>}
      </form>
    </div>
  );
}
const USE_MOCK_HINT = import.meta.env.VITE_USE_MOCKS === '1';
