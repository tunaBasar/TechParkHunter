"""Başvuru hattı: başvuran bilgileri, ilana özel paket, güvenli form doldurucu.

Güvenlik değişmezleri (kodla garanti):
- Tüm tıklamalar `safety.safe_click`, tüm yazmalar `safety.safe_fill` üzerinden.
- Son gönderim butonlarına asla basılmaz; şifre/TC alanları asla doldurulmaz.
- Pazarlama/bülten onay kutuları işaretlenmez.
- Aynı ilana ikinci kez başvuru engellenir; aynı şirket açık onay ister.
"""
