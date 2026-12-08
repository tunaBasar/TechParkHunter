import { useEffect, useState } from 'react';
import type { KeyboardTypeOptions, TextInputProps } from 'react-native';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { useAction } from '@/lib/hooks';
import { Button, ErrorBox, Field, Loading, Notice, Screen } from '@/ui';

const KB: Record<string, KeyboardTypeOptions> = { email: 'email-address', phone: 'phone-pad', linkedin: 'url', github: 'url', portfolio: 'url', postal_code: 'number-pad', graduation_year: 'number-pad' };
const AUTO: Record<string, TextInputProps['autoComplete']> = { first_name: 'given-name', middle_name: 'name-middle', last_name: 'family-name', email: 'email', phone: 'tel', postal_code: 'postal-code', country: 'country', address: 'street-address' };

/** Başvuran bilgileri: formlara girilecek iletişim verisi (CV başlığı da buradan). */
export default function Applicant() {
  const q = useQuery({ queryKey: ['applicant'], queryFn: api.applicant.get });
  const [vals, setVals] = useState<Record<string, string>>({});
  useEffect(() => {
    if (q.data) setVals(q.data.values);
  }, [q.data]);
  const save = useAction(() => api.applicant.put(vals), { ok: 'Kaydedildi.', invalidate: [['applicant']] });
  const dirty = !!q.data && JSON.stringify(vals) !== JSON.stringify(q.data.values);

  if (q.isLoading) return <Screen><Loading rows={4} /></Screen>;
  if (q.isError || !q.data) return <Screen><ErrorBox error={q.error} onRetry={() => q.refetch()} /></Screen>;
  return (
    <Screen footer={<Button style={{ flex: 1 }} title={dirty ? 'Kaydet' : 'Kaydedildi'} kind="primary" icon="save-outline" disabled={!dirty} busy={save.isPending} onPress={() => save.mutate(undefined)} />}>
      <Notice>Bu bilgiler başvuru formlarına ve CV başlığına girer. Şifre ve TC kimlik numarası burada tutulmaz, otomasyon bu alanları hiç doldurmaz.</Notice>
      {q.data.fields.map((f) => (
        <Field
          key={f.key}
          label={f.label || f.key}
          value={vals[f.key] ?? ''}
          onChangeText={(v) => setVals((s) => ({ ...s, [f.key]: v }))}
          keyboardType={KB[f.key]}
          autoComplete={AUTO[f.key] ?? 'off'}
          autoCapitalize={KB[f.key] ? 'none' : 'sentences'}
        />
      ))}
    </Screen>
  );
}
