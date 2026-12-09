/** Bildirim yakalama metinleri. Kısa, parantez içi açıklama yok. */
export const T = {
  title: 'Bildirimleri yakala',
  intro: 'LinkedIn, Indeed ve diğer iş uygulamaları',
  granted: 'İzin var',
  denied: 'İzin yok',
  grant: 'İzin ver',
  openAppInfo: 'Uygulama bilgisini aç',
  cantGrant: 'İzin açılmıyor mu?',
  restrictedTitle: 'Android bu ayarı kısıtlamış olabilir',
  restrictedSteps: [
    'Uygulama bilgisini aç.',
    'Sağ üstteki üç noktaya dokun.',
    'Kısıtlı ayarlara izin ver.',
    'Geri dön ve İzin ver’e yeniden dokun.',
  ],
  apps: 'Uygulamalar',
  recent: 'Son yakalananlar',
  none: 'Yakalanan bildirim yok',
  pending: (n: number) => `Gönderilmeyi bekleyen: ${n}`,
  androidOnly: 'Yalnız Android uygulamasında',
} as const;
