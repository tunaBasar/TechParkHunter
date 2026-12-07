import { Link } from 'react-router-dom';
import { ChevronRight } from 'lucide-react';
import { MORE } from '../lib/nav.js';
import { PageHead } from '../components/ui.jsx';

export default function More() {
  return (
    <div className="page">
      <PageHead title="Menü" />
      <div className="stack">
        {MORE.map(({ to, label, Icon }) => (
          <Link key={to} to={to} className="card row" style={{ minHeight: 56 }}>
            <Icon size={22} aria-hidden="true" /><span className="grow card-title">{label}</span><ChevronRight size={20} aria-hidden="true" />
          </Link>
        ))}
      </div>
    </div>
  );
}
