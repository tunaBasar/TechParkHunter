# Çalışan Ajan Kuralları

Bu projede birden fazla ajan aynı çalışma dizininde paralel çalışır. Önce
`docs/automation_plan.md` ve `docs/api_contract.md` dosyalarını oku.

## Kesin yasaklar

- `git commit`, `git push`, `git stash`, `git reset`, `git checkout -- <dosya>` yok.
  Commit'i koordinatör atar.
- Gerçek mail gönderme; SMTP/IMAP'i testlerde sahte nesneyle değiştir.
- Gerçek bir sitede başvuru formu gönderme, "Submit / Başvur / Gönder" gibi son
  adım butonuna basma, bağlantı isteği/mesaj gönderme.
- Hiçbir siteye giriş yapma; `backend/data/browser_profile/` profilini kullanma.
- Gerçek veriye yazma: `backend/techpark_hunter.db`, `backend/data/**`. Testlerde
  `tmp_path` ya da kopya kullan. Okuyarak inceleme serbest.
- `.env` dosyasını okuma/yazdırma; sır değerlerini log'a, test çıktısına,
  yanıtına koyma.
- `~/Desktop/job` ve `~/Desktop/projects/my-portfolio` dizinlerine dokunma.
- Backend bağımlılığı ekleme (`uv add`). Gerekirse koordinatöre mesaj at. Ön
  yüklü olanlar: anthropic, openai, google-genai, pypdf, cryptography,
  argon2-cffi, python-multipart, pyjwt, pywebpush, httpx, mcp (2.x, `FastMCP`
  yerine `mcp.server.mcpserver.MCPServer`).

## Paylaşılan dosyalar

`backend/app/main.py`, `backend/app/config.py`, `backend/app/api/deps.py`,
`backend/pyproject.toml`, `README.md`: başka ajanlar da düzenliyor olabilir.
- Düzenlemeden hemen önce dosyayı yeniden oku.
- Sadece küçük, hedefli `edit` değişiklikleri yap; dosyanın tamamını yeniden yazma.
- Kendi router'ını `main.py`'ye tek satırla ekle; tablo oluşturmayı kendi
  `init()` fonksiyonunda yap ve lifespan'e tek satırla ekle.

## Sahiplik

| Hat | Sahip olduğu yerler |
|---|---|
| `core-ai` | `backend/app/ai/` (yeni alt paketler), `backend/app/knowledge/`, `backend/app/ats/` (kural motorunu sinyale çevirme), ilgili route dosyaları |
| `sources` | `backend/app/jobs/`, `backend/app/scraping/`, `backend/app/automation/browser.py`, `backend/app/alerts/`, `docs/teknokentler.md` |
| `platform` | `backend/app/platform/` (auth, secrets, settings, push, scheduler, retention, import/export, applications), `deploy/`, `README.md` kurulum bölümü |
| `ui` | `frontend/` tamamı |

## Hatlar arası arayüzler

- **Sırlar ve ayarlar (`platform` sahibi):** `backend/app/platform/secrets.py`
  içinde `SecretStore` (`get(name) -> str | None`, `set(name, value)`,
  `delete(name)`, `names() -> list[str]`), `backend/app/platform/settings.py`
  içinde `get_setting(key, default=None)`, `set_setting(key, value)`.
  `platform` bunları ilk iş olarak yazar. Diğer hatlar bu imzalara göre kod
  yazar; dosya henüz yoksa testlerde aynı imzalı sahte nesne kullanır.
- **Tarayıcı profili (`sources` sahibi):** `backend/app/automation/browser.py`
  içinde `async with browser_session(headless: bool | None = None) as context`
  kalıcı profil (`settings.BROWSER_PROFILE_DIR`), aynı anda tek kullanım için
  kilitli. Sunucuda Xvfb ile görünür mod; ARM'da Chromium.
- **Yapay zeka çağrısı (`core-ai` sahibi):** `backend/app/ai/router.py` içinde
  `await run_task(task: str, system: str, prompt: str, schema: dict | None)`.
  Arama Profili ve Hayat Belgesi bağlamını kendisi ekler. Sağlayıcı atanmadıysa
  `ProviderNotConfigured` fırlatır.

## Kod ilkeleri

- Kullanıcı tercihleri (şehir, maaş, başlangıç, hariç şirketler, yazım tarzı)
  koda gömülmez; Arama Profili prompt'undan gelir.
- Güvenlik değişmezleri `docs/automation_plan.md` içindeki "Kodla garanti
  edilenler" listesidir; her biri için test yaz.
- Kişisel veri içeren dosyalar (`backend/data/**`) repoya girmez; örnekler
  sahte kişiyle yazılır. Kişinin geçmişinde olmayan bilgi üretme; fixture'larda
  gerçek kişiye ait iddia uydurma.
- Arayüz ve hata mesajları Türkçe.

## Bitirirken

- `cd backend && uv run pytest -q` tamamen geçmeli (frontend için
  `npx oxlint` ve `npm run build`).
- Koordinatöre rapor: değişen/eklenen dosyalar, uç noktalar, testler, bilinen
  eksikler, kullanıcının yapması gerekenler.
