/** Yapay zeka değerlendirmesi alan adlarını normalleştirir. */
export function evalOf(job) {
  const e = job.ai_eval || {};
  const decision = e.decision || e.karar || null;
  return {
    decision: ['apply', 'maybe', 'skip'].includes(decision) ? decision : null,
    score: e.score ?? e.puan ?? null,
    reason: e.reason || e.rationale || e.gerekce || '',
    risks: e.risks || e.riskler || [],
    reasons: e.reasons || [],
  };
}

export const fmtDate = (s) => (s ? new Date(s).toLocaleDateString('tr-TR', { day: 'numeric', month: 'short', year: 'numeric' }) : '');
export const fmtSize = (n) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
