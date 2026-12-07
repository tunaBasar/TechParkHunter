import { Component } from 'react';
import { useLocation } from 'react-router-dom';
import { AlertTriangle, Home, RotateCw } from 'lucide-react';

class Boundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }
  static getDerivedStateFromError(error) {
    return { error };
  }
  componentDidCatch(error, info) {
    console.error('Arayüz hatası:', error, info?.componentStack);
  }
  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return (
      <div className="page" role="alert">
        <div className="card stack" style={{ gap: 12, marginTop: 24 }}>
          <div className="row" style={{ gap: 8 }}>
            <AlertTriangle size={22} aria-hidden="true" />
            <h1 className="card-title" style={{ margin: 0 }}>Bu ekran açılamadı</h1>
          </div>
          <p className="small muted" style={{ margin: 0 }}>Beklenmeyen bir hata oluştu. Sayfayı yeniden yüklemeyi dene.</p>
          <pre className="tiny" style={{ whiteSpace: 'pre-wrap', wordBreak: 'break-word', margin: 0 }}>{String(error?.message || error)}</pre>
          <div className="row">
            <button className="btn btn-primary grow" onClick={() => window.location.reload()}><RotateCw size={20} aria-hidden="true" />Yeniden yükle</button>
            <button className="btn grow" onClick={() => { window.location.href = '/'; }}><Home size={20} aria-hidden="true" />Ana sayfaya dön</button>
          </div>
        </div>
      </div>
    );
  }
}

// Rota değişince hata durumu sıfırlansın diye konuma göre anahtarlanır.
export default function ErrorBoundary({ children }) {
  const loc = useLocation();
  return <Boundary key={loc.pathname}>{children}</Boundary>;
}
