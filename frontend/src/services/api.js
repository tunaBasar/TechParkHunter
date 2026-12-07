const API_BASE = '/api';

async function request(endpoint, options = {}) {
  const res = await fetch(`${API_BASE}${endpoint}`, {
    headers: { 'Content-Type': 'application/json', ...options.headers },
    ...options,
  });
  if (!res.ok) {
    // FastAPI hata mesajını (detail) kullanıcıya göster; yoksa durum kodu.
    let detail = null;
    try {
      const data = await res.json();
      detail = typeof data.detail === 'string' ? data.detail : null;
    } catch {
      // gövde JSON değil
    }
    const error = new Error(detail || `API Error: ${res.status}`);
    error.status = res.status;
    throw error;
  }
  return res.json();
}

export const api = {
  getCompanies: (params) => request(`/companies/?${new URLSearchParams(params)}`),
  getCompany: (id) => request(`/companies/${id}`),
  getStats: () => request('/companies/stats'),
  updateCompany: (id, data) =>
    request(`/companies/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  deleteCompany: (id) => request(`/companies/${id}`, { method: 'DELETE' }),
  findContactEmail: (id) =>
    request(`/companies/${id}/find-contact-email`, { method: 'POST' }),
  getSites: () => request('/scrape/sites'),
  startScraping: (slug) => request(`/scrape/${slug}`, { method: 'POST' }),
  getScrapingStatus: (jobId) => request(`/scrape/status/${jobId}`),
  generateBrief: (companyId) =>
    request('/ai/generate-brief', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId }),
    }),
  getJobs: (params) => request(`/jobs/?${new URLSearchParams(params)}`),
  getJob: (id) => request(`/jobs/${id}`),
  updateJob: (id, data) => request(`/jobs/${id}`, { method: 'PATCH', body: JSON.stringify(data) }),
  collectJobs: (sources) =>
    request('/jobs/collect', { method: 'POST', body: JSON.stringify({ sources: sources ?? null }) }),
  buildJobCv: (id) => request(`/jobs/${id}/cv`, { method: 'POST' }),
  atsCheck: (data) => request('/ats/check', { method: 'POST', body: JSON.stringify(data) }),
  atsCv: (data) => request('/ats/cv', { method: 'POST', body: JSON.stringify(data) }),
  getEmailPreview: (companyId) => request(`/ai/email-preview/${companyId}`),
  sendEmail: (companyId, subject, body) =>
    request('/ai/send-email', {
      method: 'POST',
      body: JSON.stringify({ company_id: companyId, subject, body }),
    }),
};
