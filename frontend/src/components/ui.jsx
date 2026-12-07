import { useEffect, useRef } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { AlertTriangle, ArrowLeft, CheckCircle2, CircleHelp, Info, Loader2, MinusCircle } from 'lucide-react';

export function PageHead({ title, back, children }) {
  const nav = useNavigate();
  return (
    <header className="page-head">
      {back && (
        <button className="btn btn-ghost icon-btn" onClick={() => (typeof back === 'string' ? nav(back) : nav(-1))} aria-label="Geri">
          <ArrowLeft size={22} aria-hidden="true" />
        </button>
      )}
      <h1>{title}</h1>
      {children}
    </header>
  );
}

export function Spinner({ label = 'Yükleniyor' }) {
  return (
    <span role="status" className="row">
      <Loader2 size={18} className="spin" aria-hidden="true" /> <span className="sr-only">{label}</span>
    </span>
  );
}

export function Loading({ rows = 4 }) {
  return (
    <div className="stack" role="status" aria-label="Yükleniyor">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" />)}
    </div>
  );
}

export function ErrorBox({ error, onRetry }) {
  if (!error) return null;
  return (
    <div className="alert err" role="alert">
      <AlertTriangle size={20} aria-hidden="true" />
      <div className="grow">
        <div>{error.message}</div>
        {onRetry && <button className="btn btn-sm" style={{ marginTop: 8 }} onClick={onRetry}>Tekrar dene</button>}
      </div>
    </div>
  );
}

export function Empty({ icon: Icon = Info, title, children }) {
  return (
    <div className="empty">
      <Icon size={36} aria-hidden="true" />
      <h2>{title}</h2>
      {children && <p className="small" style={{ maxWidth: 360 }}>{children}</p>}
    </div>
  );
}

export function Notice({ kind = 'info', icon: Icon = Info, children }) {
  return (
    <div className={`alert ${kind === 'warn' ? 'warn' : kind === 'err' ? 'err' : ''}`} role={kind === 'err' ? 'alert' : undefined}>
      <Icon size={20} aria-hidden="true" />
      <div className="grow">{children}</div>
    </div>
  );
}

const DECISIONS = {
  apply: { label: 'Başvur', cls: 'pill-apply', Icon: CheckCircle2 },
  maybe: { label: 'Belki', cls: 'pill-maybe', Icon: CircleHelp },
  skip: { label: 'Geç', cls: 'pill-skip', Icon: MinusCircle },
};
export function DecisionPill({ decision }) {
  const d = DECISIONS[decision];
  if (!d) return <span className="pill pill-info">Değerlendirilmedi</span>;
  return <span className={`pill ${d.cls}`}><d.Icon size={14} aria-hidden="true" />{d.label}</span>;
}


export function Field({ label, hint, error, id, children }) {
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      {children}
      {hint && <span className="hint" id={`${id}-hint`}>{hint}</span>}
      {error && <span className="error-text" id={`${id}-err`} role="alert">{error}</span>}
    </div>
  );
}

export function Switch({ checked, onChange, label }) {
  return <button type="button" role="switch" aria-checked={checked} aria-label={label} className="switch" onClick={() => onChange(!checked)} />;
}

export function Sheet({ title, onClose, children }) {
  const ref = useRef(null);
  useEffect(() => {
    const prev = document.activeElement;
    ref.current?.querySelector('button, input, textarea, select')?.focus();
    const key = (e) => e.key === 'Escape' && onClose();
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('keydown', key); prev?.focus?.(); };
  }, [onClose]);
  return (
    <div className="sheet-back" onClick={onClose}>
      <div className="sheet stack" role="dialog" aria-modal="true" aria-label={title} ref={ref} onClick={(e) => e.stopPropagation()}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  );
}

export function ConfirmSheet({ title, text, confirmLabel, onConfirm, onClose, busy }) {
  return (
    <Sheet title={title} onClose={onClose}>
      <p className="muted">{text}</p>
      <button className="btn btn-primary btn-block" onClick={onConfirm} disabled={busy}>{busy && <Spinner />}{confirmLabel}</button>
      <button className="btn btn-block" onClick={onClose}>Vazgeç</button>
    </Sheet>
  );
}

export function LinkCard({ to, children }) {
  return <Link to={to} className="card">{children}</Link>;
}

