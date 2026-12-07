import { useCallback, useEffect, useState } from 'react';
import { ExternalLink, FileText, RefreshCw } from 'lucide-react';
import { api } from '../services/api';
import { useToast } from '../components/Toast';
import EmptyState from '../components/EmptyState';

const STATUS_LABELS = {
  new: 'Yeni',
  shortlisted: 'Başvurulacak',
  packet_ready: 'Paket hazır',
  applied: 'Başvuruldu',
  skipped: 'Geçildi',
  interview: 'Mülakat',
  rejected: 'Reddedildi',
};

export function ScoreBadge({ score, base }) {
  if (score == null) return <span className="badge badge-muted">–</span>;
  const cls = score >= 70 ? 'badge-success' : score >= 50 ? 'badge-warning' : 'badge-error';
  return (
    <span className={`badge ${cls} score-badge`} title={base != null ? `Mevcut CV: ${base}` : undefined}>
      {score}
    </span>
  );
}

export function Chips({ items, kind = 'muted', max = 6 }) {
  if (!items?.length) return null;
  return (
    <div className="chips">
      {items.slice(0, max).map((x) => (
        <span key={x} className={`chip chip-${kind}`}>{x}</span>
      ))}
      {items.length > max && <span className="chip chip-muted">+{items.length - max}</span>}
    </div>
  );
}

function Jobs() {
  const { showToast } = useToast();
  const [jobs, setJobs] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [collecting, setCollecting] = useState(false);
  const [building, setBuilding] = useState(null);
  const [filters, setFilters] = useState({ min_score: 50, hide_knocked_out: true, status: '', q: '' });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const params = Object.fromEntries(
        Object.entries(filters).filter(([, v]) => v !== '' && v !== null && v !== false),
      );
      const data = await api.getJobs(params);
      setJobs(data.jobs);
      setTotal(data.total);
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setLoading(false);
    }
  }, [filters, showToast]);

  useEffect(() => {
    document.title = 'TechPark Hunter | İlanlar';
    load();
  }, [load]);

  const handleCollect = async () => {
    setCollecting(true);
    try {
      const r = await api.collectJobs();
      const errors = Object.entries(r.sources)
        .filter(([, s]) => s.status === 'error')
        .map(([id]) => id);
      showToast(
        `${r.collected} ilan tarandı, ${r.new} yeni${errors.length ? ` (hata: ${errors.join(', ')})` : ''}`,
        errors.length ? 'warning' : 'success',
      );
      load();
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setCollecting(false);
    }
  };

  const handleCv = async (job) => {
    setBuilding(job.id);
    try {
      const r = await api.buildJobCv(job.id);
      if (!r.render.fits_one_page) showToast('CV tek sayfaya sığmadı, kontrol et', 'warning');
      window.open(r.pdf_url, '_blank');
    } catch (err) {
      showToast(err.message, 'error');
    } finally {
      setBuilding(null);
    }
  };

  const handleStatus = async (job, status) => {
    try {
      await api.updateJob(job.id, { status });
      setJobs((prev) => prev.map((j) => (j.id === job.id ? { ...j, status } : j)));
    } catch (err) {
      showToast(err.message, 'error');
    }
  };

  const setFilter = (key, value) => setFilters((f) => ({ ...f, [key]: value }));

  return (
    <div className="fade-in">
      <div className="page-header page-header-with-actions">
        <div>
          <h2>İş İlanları</h2>
          <p>
            {total} ilan · puan = ilana özel CV ile ATS anahtar kelime uyumu (eleyici kurallar
            sonrası)
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={handleCollect} disabled={collecting}>
          <RefreshCw size={16} className={collecting ? 'spin' : ''} />
          {collecting ? 'Toplanıyor...' : 'İlanları topla'}
        </button>
      </div>

      <div className="filter-bar">
        <input
          className="input filter-search"
          placeholder="Başlık, şirket, açıklama ara..."
          value={filters.q}
          onChange={(e) => setFilter('q', e.target.value)}
        />
        <select
          className="input filter-select"
          value={filters.min_score}
          onChange={(e) => setFilter('min_score', e.target.value === '' ? '' : Number(e.target.value))}
        >
          <option value="">Tüm puanlar</option>
          <option value={40}>40+</option>
          <option value={50}>50+</option>
          <option value={60}>60+</option>
          <option value={70}>70+</option>
        </select>
        <select
          className="input filter-select"
          value={filters.status}
          onChange={(e) => setFilter('status', e.target.value)}
        >
          <option value="">Tüm durumlar</option>
          {Object.entries(STATUS_LABELS).map(([v, l]) => (
            <option key={v} value={v}>{l}</option>
          ))}
        </select>
        <label className="filter-check">
          <input
            type="checkbox"
            checked={filters.hide_knocked_out}
            onChange={(e) => setFilter('hide_knocked_out', e.target.checked)}
          />
          Elenenleri gizle
        </label>
      </div>

      {!loading && jobs.length === 0 && (
        <EmptyState
          title="İlan yok"
          description="'İlanları topla' ile kaynakları tarayın ya da filtreleri gevşetin."
        />
      )}

      <div className="job-list">
        {jobs.map((job) => (
          <div key={job.id} className="card job-card">
            <div className="job-card-main">
              <ScoreBadge score={job.ats.score} base={job.ats.base_score} />
              <div className="job-card-body">
                <div className="job-title-row">
                  <a href={job.url} target="_blank" rel="noreferrer" className="job-title">
                    {job.title} <ExternalLink size={13} />
                  </a>
                </div>
                <div className="job-meta">
                  {job.company} · {job.location} · <span className="job-source">{job.source}</span>
                  {job.salary ? ` · ${job.salary}` : ''}
                </div>
                <Chips items={job.ats.knockouts} kind="error" />
                <Chips items={job.ats.flags} kind="warning" />
                <Chips items={job.ats.matched} kind="success" max={8} />
                {job.ats.missing?.length > 0 && (
                  <div className="job-missing">
                    Eksik: <Chips items={job.ats.missing} kind="muted" max={8} />
                  </div>
                )}
              </div>
              <div className="job-actions">
                <select
                  className="input filter-select"
                  value={job.status}
                  onChange={(e) => handleStatus(job, e.target.value)}
                >
                  {Object.entries(STATUS_LABELS).map(([v, l]) => (
                    <option key={v} value={v}>{l}</option>
                  ))}
                </select>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={building === job.id}
                  onClick={() => handleCv(job)}
                >
                  <FileText size={15} />
                  {building === job.id ? 'Hazırlanıyor...' : 'İlana özel CV'}
                </button>
              </div>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export default Jobs;
