import { useState } from 'react';
import { api } from '../services/api';
import { useToast } from './Toast';

function simpleMarkdownToHtml(markdown) {
  const escaped = markdown
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;');

  const lines = escaped.split('\n');
  const html = [];
  let inList = false;

  for (const line of lines) {
    const listMatch = line.match(/^-\s+(.*)$/);
    if (listMatch) {
      if (!inList) {
        html.push('<ul>');
        inList = true;
      }
      html.push(`<li>${listMatch[1]}</li>`);
      continue;
    }
    if (inList) {
      html.push('</ul>');
      inList = false;
    }

    let formatted = line
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.+?)\*/g, '<em>$1</em>');

    if (/^###\s+/.test(formatted)) {
      html.push(`<h5>${formatted.replace(/^###\s+/, '')}</h5>`);
    } else if (/^##\s+/.test(formatted)) {
      html.push(`<h4>${formatted.replace(/^##\s+/, '')}</h4>`);
    } else if (/^#\s+/.test(formatted)) {
      html.push(`<h3>${formatted.replace(/^#\s+/, '')}</h3>`);
    } else if (formatted.trim() === '') {
      html.push('<br/>');
    } else {
      html.push(`<p>${formatted}</p>`);
    }
  }
  if (inList) html.push('</ul>');

  return html.join('\n');
}

function AIGeneratorPanel({ companyId, companyName, contactEmail, onEmailSent }) {
  const { showToast } = useToast();
  const [brief, setBrief] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [copied, setCopied] = useState(false);
  const [showHelp, setShowHelp] = useState(false);
  const [sendingEmail, setSendingEmail] = useState(false);
  const [preview, setPreview] = useState(null);
  const [loadingPreview, setLoadingPreview] = useState(false);

  const handleGenerate = async () => {
    setLoading(true);
    setError(null);
    try {
      const result = await api.generateBrief(companyId);
      setBrief(result.brief_markdown);
      showToast('Başvuru brief\'i oluşturuldu', 'success');
    } catch (err) {
      const message = err.message || 'Brief oluşturulamadı.';
      setError(message);
      showToast(message, 'error');
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = () => {
    if (!brief) return;
    navigator.clipboard.writeText(brief);
    setCopied(true);
    showToast('Panoya kopyalandı!', 'info');
    setTimeout(() => setCopied(false), 2000);
  };

  // Önce gönderilecek maili göster; gönderim geri alınamaz.
  const handleOpenPreview = async () => {
    setLoadingPreview(true);
    try {
      setPreview(await api.getEmailPreview(companyId));
    } catch (err) {
      showToast(err.message || 'Mail önizlemesi alınamadı.', 'error');
    } finally {
      setLoadingPreview(false);
    }
  };

  const handleSendEmail = async () => {
    setSendingEmail(true);
    try {
      const result = await api.sendEmail(companyId);
      showToast(`Mail gönderildi: ${result.sent_to}`, 'success');
      setPreview(null);
      onEmailSent?.(result);
    } catch (err) {
      showToast(err.message || 'Mail gönderilemedi.', 'error');
    } finally {
      setSendingEmail(false);
    }
  };

  return (
    <div className="card ai-generator-panel">
      <div className="ai-generator-header">
        <div>
          <h4 style={{ marginBottom: '0.25rem' }}>📋 Başvuru Brief'i Oluştur</h4>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>
            {companyName} için şirket ve profil bilgisini birleştiren bir brief hazırlanır.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-primary"
          disabled={loading}
          onClick={handleGenerate}
        >
          {loading ? 'Oluşturuluyor...' : '📋 Brief Oluştur'}
        </button>
      </div>

      {error && (
        <div className="card ai-error-card">
          <p>{error}</p>
          <button type="button" className="btn btn-secondary" onClick={handleGenerate}>
            Tekrar Dene
          </button>
        </div>
      )}

      {brief && !error && (
        <div className="ai-result-block">
          <div className="ai-result-actions">
            <button type="button" className="btn btn-ghost" onClick={handleCopy}>
              {copied ? 'Kopyalandı! ✅' : '📋 Kopyala'}
            </button>
            <button type="button" className="btn btn-ghost" onClick={handleGenerate} disabled={loading}>
              🔄 Yeniden Oluştur
            </button>
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => setShowHelp((v) => !v)}
            >
              💡 Cowork'te nasıl kullanılır?
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!contactEmail || sendingEmail || loadingPreview}
              title={!contactEmail ? 'Bu şirket için kayıtlı bir e-posta adresi yok' : undefined}
              onClick={handleOpenPreview}
            >
              {loadingPreview ? 'Hazırlanıyor...' : '📧 Mail Gönder'}
            </button>
          </div>

          {!contactEmail && (
            <div className="ai-help-hint">
              Bu şirket için kayıtlı bir iletişim e-postası bulunamadı, mail gönderilemiyor.
            </div>
          )}

          {showHelp && (
            <div className="ai-help-hint">
              Bu metni kopyalayıp Claude Cowork'e yapıştırın, e-posta ve CV önerilerini orada
              oluşturun.
            </div>
          )}

          <div
            className="ai-markdown-output"
            dangerouslySetInnerHTML={{ __html: simpleMarkdownToHtml(brief) }}
          />
        </div>
      )}

      {preview && (
        <div className="confirm-dialog-overlay" onClick={() => !sendingEmail && setPreview(null)}>
          <div className="card email-preview-dialog" onClick={(e) => e.stopPropagation()}>
            <h4>Gönderilecek mail</h4>
            <div className="email-preview-meta">
              <div><strong>Kime:</strong> {preview.to}</div>
              <div><strong>Konu:</strong> {preview.subject}</div>
              <div>
                <strong>Ek:</strong>{' '}
                {preview.cv_found ? preview.attachment : 'CV dosyası bulunamadı (CV_PATH)'}
              </div>
            </div>
            {preview.blocked_reason && (
              <div className="email-preview-warning">{preview.blocked_reason}</div>
            )}
            {preview.warnings?.length > 0 && (
              <div className="email-preview-warning">
                Adresi kontrol et: {preview.warnings.join('; ')}
              </div>
            )}
            <pre className="email-preview-body">{preview.body}</pre>
            <div className="confirm-dialog-actions">
              <button
                type="button"
                className="btn btn-ghost"
                disabled={sendingEmail}
                onClick={() => setPreview(null)}
              >
                Vazgeç
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={sendingEmail || Boolean(preview.blocked_reason) || !preview.cv_found}
                onClick={handleSendEmail}
              >
                {sendingEmail ? 'Gönderiliyor...' : 'Gönder'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default AIGeneratorPanel;
