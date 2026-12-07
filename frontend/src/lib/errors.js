// 409: sağlayıcı atanmamış. Kullanıcıyı Sağlayıcılar ekranına yönlendiren mesaj.
export const NO_PROVIDER = 'Bu iş için yapay zeka sağlayıcısı atanmamış.';
export const isNoProvider = (e) => e && e.status === 409;
