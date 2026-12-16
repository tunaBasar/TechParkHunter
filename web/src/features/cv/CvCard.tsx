import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from '@/api';
import { errMsg, fmtDate } from '@/lib/format';
import { pickFile } from '@/lib/pick';
import { Button, Card, ConfirmSheet, ErrorBox, Loading, Row, Txt } from '@/ui';
import { useToast } from '@/ui/Toast';

const PDF_TYPES = ['application/pdf'];
const MAX_BYTES = 5 * 1024 * 1024;

/** "Mevcut CV'n": ATS temel puanının hesaplandığı CV.pdf'i yükler, gösterir, siler. */
export default function CvCard() {
  const toast = useToast();
  const qc = useQueryClient();
  const cv = useQuery({ queryKey: ['cv'], queryFn: api.cv.get });
  const [busy, setBusy] = useState<'up' | 'del' | null>(null);
  const [ask, setAsk] = useState(false);

  async function done(msg: string, n?: number) {
    toast(n ? `${msg} ${n} ilan yeniden puanlandı.` : msg);
    await qc.invalidateQueries({ queryKey: ['cv'] });
    await qc.invalidateQueries({ queryKey: ['jobs'] });
  }
  async function upload() {
    try {
      const f = await pickFile(PDF_TYPES);
      if (!f) return;
      if (!/\.pdf$/i.test(f.name)) return toast('Yalnız .pdf', 'err');
      if (f.file && f.file.size > MAX_BYTES) return toast("Dosya 5 MB'tan büyük olamaz.", 'err');
      setBusy('up');
      const r = await api.cv.upload(f);
      await done('CV yüklendi.', r.rescored);
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setBusy(null);
    }
  }
  async function remove() {
    try {
      setBusy('del');
      const r = await api.cv.remove();
      setAsk(false);
      await done('CV silindi.', r.rescored);
    } catch (e) {
      toast(errMsg(e), 'err');
    } finally {
      setBusy(null);
    }
  }

  const d = cv.data;
  return (
    <Card>
      <Txt variant="h2">Mevcut CV'n</Txt>
      <Txt variant="small" muted>ATS önce puanı bu CV'den hesaplanır.</Txt>
      {cv.isLoading ? (
        <Loading rows={1} />
      ) : cv.isError ? (
        <ErrorBox error={cv.error} onRetry={() => cv.refetch()} />
      ) : d?.present ? (
        <>
          <Txt>{`${d.filename ?? 'cv.pdf'}, ${fmtDate(d.uploaded_at)}`}</Txt>
          <Txt variant="small" muted>
            {d.skills.length ? `Tanınan beceriler: ${d.skills.join(', ')}` : 'Tanınan beceri yok'}
          </Txt>
        </>
      ) : (
        <Txt variant="small" muted>CV yüklenmedi. Puan şimdilik CV envanterinden hesaplanıyor.</Txt>
      )}
      <Row>
        <Button title={d?.present ? 'Yenisini yükle' : 'CV.pdf seç ve yükle'} icon="cloud-upload-outline" kind="primary" busy={busy === 'up'} onPress={upload} />
        {d?.present ? <Button title="Sil" icon="trash-outline" kind="danger" busy={busy === 'del'} onPress={() => setAsk(true)} /> : null}
      </Row>
      <ConfirmSheet visible={ask} danger title="CV silinsin mi?" text="ATS temel puanı CV envanterine döner." confirmLabel="Sil" busy={busy === 'del'} onClose={() => setAsk(false)} onConfirm={remove} />
    </Card>
  );
}
