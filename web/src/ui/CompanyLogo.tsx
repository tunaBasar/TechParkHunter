import { memo, useEffect, useState } from 'react';
import { Image, Platform, StyleSheet, Text, View } from 'react-native';
import { apiUrl, authHeaders } from '@/api/client';
import { family } from '@/theme';

/** Yedek kutu renkleri: açık zemin, koyu yazı. Her çift AA kontrastlı, iki temada da okunur. */
const TINTS: [string, string][] = [
  ['#E0E7FF', '#3730A3'],
  ['#FCE7F3', '#9D174D'],
  ['#DCFCE7', '#166534'],
  ['#FEF3C7', '#92400E'],
  ['#E0F2FE', '#075985'],
  ['#EDE9FE', '#5B21B6'],
  ['#FFE4E6', '#9F1239'],
  ['#CCFBF1', '#115E59'],
];

/** Firma adından baş harfler: en çok iki kelimenin ilk harfi. */
export function initials(name: string | null | undefined): string {
  const words = (name ?? '').replace(/[^\p{L}\p{N}\s]/gu, ' ').trim().split(/\s+/).filter(Boolean);
  if (!words.length) return '?';
  return words.slice(0, 2).map((w) => w[0]).join('').toLocaleUpperCase('tr');
}

/** Firma adından kararlı renk çifti. */
export function tintFor(name: string | null | undefined): [string, string] {
  const s = (name ?? '').trim().toLocaleLowerCase('tr');
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) >>> 0;
  return TINTS[h % TINTS.length];
}

export const logoUrl = (domain: string) => apiUrl(`/logo?domain=${encodeURIComponent(domain)}`);

/** Web: <img> Authorization göndermez. Logo fetch ile alınır, blob URL paylaşılır; son kullanan kalkınca bırakılır. */
type WebEntry = { p: Promise<string | null>; url: string | null; refs: number };
const webCache = new Map<string, WebEntry>();

export function acquireWebLogo(domain: string): Promise<string | null> {
  let e = webCache.get(domain);
  if (!e) {
    const entry: WebEntry = { url: null, refs: 0, p: Promise.resolve(null) };
    entry.p = fetch(logoUrl(domain), { headers: authHeaders() })
      .then(async (r) => {
        const type = r.headers.get('content-type') ?? '';
        if (!r.ok || !type.startsWith('image/')) return null;
        entry.url = URL.createObjectURL(await r.blob());
        if (entry.refs <= 0) releaseEntry(domain, entry);
        return entry.url;
      })
      .catch(() => null);
    webCache.set(domain, entry);
    e = entry;
  }
  e.refs += 1;
  return e.p;
}

function releaseEntry(domain: string, e: WebEntry) {
  if (e.url) URL.revokeObjectURL(e.url);
  if (webCache.get(domain) === e) webCache.delete(domain);
}

export function releaseWebLogo(domain: string) {
  const e = webCache.get(domain);
  if (!e) return;
  e.refs -= 1;
  if (e.refs <= 0 && e.url) releaseEntry(domain, e);
}

/** Testler için. */
export const _webLogoCache = webCache;

function useWebLogo(domain: string): string | null | undefined {
  const [src, setSrc] = useState<string | null | undefined>(undefined);
  useEffect(() => {
    if (Platform.OS !== 'web' || !domain) return;
    let live = true;
    setSrc(undefined);
    acquireWebLogo(domain).then((u) => live && setSrc(u));
    return () => {
      live = false;
      releaseWebLogo(domain);
    };
  }, [domain]);
  return src;
}

export type CompanyLogoProps = { company: string | null | undefined; domain?: string | null; size?: number };

/** Firma logosu: domain varsa sunucudaki /api/logo, yüklenemezse ya da domain yoksa baş harfli renkli kutu. */
export const CompanyLogo = memo(function CompanyLogo({ company, domain, size = 44 }: CompanyLogoProps) {
  const [failed, setFailed] = useState<string | null>(null);
  const d = (domain ?? '').trim();
  const box = { width: size, height: size, borderRadius: Math.round(size * 0.28) };
  const web = Platform.OS === 'web';
  const webSrc = useWebLogo(web ? d : '');
  const uri = web ? webSrc : d ? logoUrl(d) : null;
  if (d && failed !== d && (!web || webSrc !== null)) {
    if (web && !uri) return <View style={[styles.box, box, { backgroundColor: '#FFFFFF' }]} accessible={false} />;
    return (
      <View style={[styles.box, box, { backgroundColor: '#FFFFFF' }]} accessible={false}>
        <Image
          testID="company-logo-img"
          source={web ? { uri: uri! } : { uri: uri!, headers: authHeaders() }}
          style={{ width: size * 0.72, height: size * 0.72 }}
          resizeMode="contain"
          onError={() => setFailed(d)}
          accessibilityIgnoresInvertColors
        />
      </View>
    );
  }
  const [bg, fg] = tintFor(company);
  return (
    <View testID="company-logo-initials" style={[styles.box, box, { backgroundColor: bg }]} accessible={false}>
      <Text style={{ color: fg, fontFamily: family['700'], fontSize: Math.round(size * 0.38) }}>{initials(company)}</Text>
    </View>
  );
});

const styles = StyleSheet.create({
  box: { alignItems: 'center', justifyContent: 'center', overflow: 'hidden', borderWidth: StyleSheet.hairlineWidth, borderColor: 'rgba(27,26,61,0.10)' },
});
