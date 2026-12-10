# AGENTS.md

TechPark Hunter: a multi-user job search and application assistant. A FastAPI server, an Expo app (Android and web), a form-filling engine and a Chrome/Edge extension. User-facing text is Turkish. Human docs: [README.md](README.md).

## Map

| Path | What |
|---|---|
| `backend/` | FastAPI server, Python 3.12, uv. Per-user data under `DATA_DIR/users/<id>/`. |
| `mobile/` | Expo app. Android build and the web UI. Read `mobile/AGENTS.md` before editing. |
| `engine/` | Form-filling engine, TypeScript. Injected by the Android in-app browser and the extension. |
| `extension/` | MV3 extension, WXT. |
| `deploy/` | Docker Compose, Caddy, `sync.sh`, `publish_apk.sh`, `pull_backup.sh`. |
| `docs/api_contract.md` | API contract. Read before touching any endpoint. |
| `docs/gelistirme.md` | Make targets, adding a technopark site, Claude MCP connector. |
| `docs/agents/WORKER_RULES.md` | Internal rules for the maintainer's own worker agents. Read it when you change product code. |

## Commands

```bash
cd backend && uv sync && uv run pytest -q
cd mobile && npm install && npx tsc --noEmit && npx jest
cd engine && npm install && npm test
cd extension && npm install && npm test && npm run typecheck
cd backend && AUTH_REQUIRED=false uv run uvicorn app.main:app --reload --port 8000
cd mobile && npx expo start --web
bash -n deploy/*.sh
```

Every change ends with the tests of the touched package green.

## Hard rules

These protect real people's job applications and accounts. They hold in code, tests, fixtures and in what you do on a user's machine.

1. **Submit stays human.** The engine and you never press a submit or send button on a job form, email or message. Two exceptions exist, both off by default, both enforced in code: LinkedIn Easy Apply after the user taps the in-app approval card, and batch apply when the user has turned on `batch_auto_submit` and approved that batch (only complete forms, only within 24 hours of approval, single `batchSubmit` in `engine/src/safe.ts`). Never turn either on for a user, and add no other exception.
2. **Sensitive fields stay empty.** Passwords and Turkish national ID (TC) fields are never filled, stored or sent. Marketing checkboxes stay unchecked. Consent checkboxes belong to the user.
3. **Fake people only.** Examples, fixtures and docs use a fake person such as Deniz Yılmaz, `deniz@example.com`. Real CVs, life documents, application history, emails, phone numbers and addresses never enter the repo. `backend/data/**` and `.env` files are gitignored, keep them so.
4. **Secrets stay in the vault.** API keys, tokens, passwords, `TPH_MASTER_KEY` and keystore details never go to an AI prompt, a log line, a commit or the chat transcript. Ask the user to type secrets into the app or into `.env` themselves.
5. **Ask before changing a user's account.** Settings, providers, search schedule, Easy Apply, deleting data or users: describe the change and wait for a yes.
6. **Multi-user product.** Every per-person value (city, salary, target roles, excluded companies, writing style, server address of one person) comes from that user's settings or Search Profile. Hardcode none of it.
7. **Facts come from the Life Document.** Generated CVs and cover letters use only what the user's Hayat Belgesi says. Invent nothing.

## Helping a user install

Find out which path first: the **ready server** run by the maintainer, or **their own server**.

### Ready server, Android

Ask for: the invite code from Tuna, the email they want to use.

1. Phone browser: open `https://<server>/indir/techparkhunter.apk`, install. The app's login screen already carries the default server.
2. Register with invite code, email, name, password of at least 8 characters.
3. Walk through README section 3 in order: Sağlayıcılar, Hayat Belgesi, Başvuran bilgileri, Arama Profili and Arama planı, Platformlar. The user types API keys and tokens into the app.
4. Done when the user presses **Ara** and sees progress on the feed.

Desktop users also get the web UI at `https://<server>` and the extension per `extension/README.md`.

### Own server

Ask for: server IP or domain, SSH user, path to their SSH key file, whether they want a custom APK and keystore details for it. Never ask for the key contents.

1. Server: Docker installed, ports 80 and 443 open, repo cloned to `~/techparkhunter`.
2. `cp backend/.env.example backend/.env`, `deploy/.env` with `DOMAIN=`. Fill `backend/.env` per README section 5. Remind the user to back up `TPH_MASTER_KEY` off the server. Delete empty `DATA_DIR` and `DATABASE_URL` lines.
3. From the user's machine: `TPH_SSH=user@host TPH_SSH_KEY=<key path> deploy/sync.sh`. Done when it prints `Tamam: https://<domain>`.
4. Setup code: `cd ~/techparkhunter/deploy && docker compose exec api cat /app/data/setup_code.txt`. The first account becomes admin.
5. Invites from **Ben > Arkadaşlar** in the app.
6. Custom APK only if asked: README section 5, "Kendi sunucu adresinle APK". The stock APK already lets users change the server on the login screen.

### Before each step

- Show the command and what it changes. Run commands that touch a remote server or a user account only after the user agrees.
- `deploy/sync.sh` ships the committed HEAD only. Commit only when the user asks.
- Regenerating `TPH_MASTER_KEY` makes every stored secret unreadable. Keep the existing one.

## Troubleshooting

README section 8 covers Play Protect, a stuck "Sunucuya bağlanılıyor", LinkedIn 429, the Claude usage limit, Indeed blocking server IPs, and the notification permission. Health check: `curl -fsS https://<domain>/health` returns `{"status":"healthy"}`.
