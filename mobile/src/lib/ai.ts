import { useQuery } from '@tanstack/react-query';
import { api } from '@/api';
import { ApiError } from '@/api/client';
import type { Activity } from '@/api/schemas';

/** Bugünün özeti; sunucu desteklemiyorsa (404) null, ekran özeti gizler. */
export function useActivity() {
  return useQuery({
    queryKey: ['activity'],
    queryFn: async () => {
      try {
        return await api.activityToday();
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
    retry: false,
    staleTime: 60_000,
  });
}

/** Yapay zekanın kullanıcıya görünen adı: sağlayıcı etiketi, yoksa "Yapay zeka". */
export function aiName(activity: Activity | null | undefined, providers?: { label?: string | null; type?: string | null }[] | null): string {
  const l = activity?.provider?.label?.trim() || providers?.find((p) => p.label?.trim())?.label?.trim();
  return l || 'Yapay zeka';
}

export function useAiName(): string {
  const a = useActivity();
  const p = useQuery({ queryKey: ['providers'], queryFn: api.ai.providers, staleTime: 5 * 60_000 });
  return aiName(a.data, p.data as never);
}

/** Özet cümleleri: "Claude bugün 9 ilan okudu. 2 tanesi sana uygun, 2 tanesi için CV hazır." */
export function summaryLines(a: Activity, name: string): { title: string; detail: string } {
  const n = (v: number | null | undefined) => v ?? 0;
  if (!n(a.evaluated) && !n(a.packets_ready) && !n(a.packets_generating)) {
    return { title: `${name} bugün henüz ilan okumadı.`, detail: a.last_collect_at ? 'Yeni ilanlar toplandıkça okuyup puanlayacak.' : 'İlanlar toplanınca okuyup puanlayacak.' };
  }
  const title = `${name} bugün ${n(a.evaluated)} ilan okudu.`;
  const parts: string[] = [];
  parts.push(n(a.recommended) ? `${n(a.recommended)} tanesi sana uygun` : 'Hiçbiri sana yeterince uygun değil');
  if (n(a.packets_ready)) parts.push(`${n(a.packets_ready)} tanesi için CV ve ön yazı hazır`);
  if (n(a.packets_generating)) parts.push(`${n(a.packets_generating)} tanesi hazırlanıyor`);
  return { title, detail: `${parts.join(', ')}.` };
}
