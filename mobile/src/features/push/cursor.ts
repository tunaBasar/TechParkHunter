/**
 * "Son görülen" bildirim imleci (id bazlı). Saf karar fonksiyonu, birim testli.
 * İmleç yalnızca yerel bildirim gösterildiğinde ya da liste ekranı öndeyken açıkken ilerler;
 * arka plandan dönüşte kaçan birden çok öğe tek bir özet bildirimle gösterilir.
 */
export type Item = { id: number | string; title: string; body: string; url: string; read_at: string | null };
export type Plan =
  | { kind: 'none'; advanceTo: number | null }
  | { kind: 'single'; item: Item; advanceTo: number }
  | { kind: 'summary'; count: number; title: string; body: string; url: string; advanceTo: number };

export const numId = (n: Pick<Item, 'id'>) => (typeof n.id === 'number' ? n.id : parseInt(String(n.id), 10) || 0);
export const maxId = (list: Pick<Item, 'id'>[]) => list.reduce((m, n) => Math.max(m, numId(n)), 0);

/**
 * @param seen  kalıcı imleç; null = hiç kaydedilmemiş (ilk kurulum: eskiler öttürülmez)
 * @param opts.fcm cihaz FCM ile kayıtlı: sunucu zaten bildirdi, yerel gösterim yok
 * @param opts.viewing liste ekranı öndeyken açık: kullanıcı görüyor, gösterim yok
 */
export function plan(list: Item[], seen: number | null, opts: { fcm?: boolean; viewing?: boolean } = {}): Plan {
  const top = maxId(list);
  if (seen === null || opts.fcm || opts.viewing) return { kind: 'none', advanceTo: Math.max(top, seen ?? 0) };
  const fresh = list.filter((n) => numId(n) > seen && !n.read_at).sort((a, b) => numId(b) - numId(a));
  if (!fresh.length) return { kind: 'none', advanceTo: null };
  const advanceTo = numId(fresh[0]);
  if (fresh.length === 1) return { kind: 'single', item: fresh[0], advanceTo };
  return {
    kind: 'summary',
    count: fresh.length,
    title: `${fresh.length} yeni bildirim`,
    body: fresh.slice(0, 3).map((n) => n.title || n.body).filter(Boolean).join(' · '),
    url: '/bildirimler',
    advanceTo,
  };
}
