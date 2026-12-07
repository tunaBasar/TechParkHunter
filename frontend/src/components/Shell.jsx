import { NavLink, Outlet } from 'react-router-dom';
import { Sparkles } from 'lucide-react';
import { MAIN, MORE } from '../lib/nav.js';


export default function Shell() {
  return (
    <div className="app">
      <a href="#icerik" className="skip-link">İçeriğe geç</a>
      <nav className="side-nav" aria-label="Ana gezinme">
        <div className="brand"><span className="logo" style={{ width: 36, height: 36, borderRadius: 10 }}><Sparkles size={20} aria-hidden="true" /></span>TechPark Hunter</div>
        {[...MAIN.filter((m) => m.to !== '/menu'), ...MORE].map(({ to, label, Icon, end }) => (
          <NavLink key={to} to={to} end={end}><Icon size={20} aria-hidden="true" />{label}</NavLink>
        ))}
      </nav>
      <main className="main" id="icerik">
        <Outlet />
      </main>
      <nav className="bottom-nav" aria-label="Ana gezinme">
        {MAIN.map(({ to, label, Icon, end }) => (
          <NavLink key={to} to={to} end={end}><Icon size={22} aria-hidden="true" />{label}</NavLink>
        ))}
      </nav>
    </div>
  );
}
