# AGENTS.md

TechPark Hunter: a multi-user job search and application assistant. A FastAPI server, an Expo web app installed as a desktop app (PWA) and connected to Claude Desktop over MCP, a form-filling engine and a Chrome/Edge extension. User-facing text is Turkish. Human docs: [README.md](README.md).

## Map

| Path | What |
|---|---|
| `backend/` | FastAPI server, Python 3.12, uv. Per-user data under `DATA_DIR/users/<id>/`. |
| `web/` | Expo web app, desktop only. Read `web/AGENTS.md` before editing. |
| `engine/` | Form-filling engine, TypeScript. Injected by the extension. |
| `extension/` | MV3 extension, WXT. |
| `deploy/` | Docker Compose, Caddy, `sync.sh`, `pull_backup.sh`. |
| `docs/api_contract.md` | API contract. Read before touching any endpoint. |
| `docs/gelistirme.md` | Make targets, adding a technopark site, Claude Desktop and its MCP tools. |
| `docs/agents/WORKER_RULES.md` | Internal rules for the maintainer's own worker agents. Read it when you change product code. |

## Commands

```bash
cd backend && uv sync && uv run pytest -q
cd web && npm install && npx tsc --noEmit && npx jest
cd engine && npm install && npm test
cd extension && npm install && npm test && npm run typecheck
cd backend && AUTH_REQUIRED=false uv run uvicorn app.main:app --reload --port 8000
cd web && npx expo start --web
bash -n deploy/*.sh
```

Every change ends with the tests of the touched package green.

## Hard rules

These protect real people's job applications and accounts. They hold in code, tests, fixtures and in what you do on a user's machine.

1. **Submit stays human.** The user always presses every submit, apply or send button on a job form, email or message. The engine, the extension, the app, MCP tools and you fill and prepare only. There are no exceptions, and add none.
2. **Sensitive fields stay empty.** Passwords and Turkish national ID (TC) fields are never filled, stored or sent. Marketing checkboxes stay unchecked. Consent checkboxes belong to the user.
3. **Fake people only.** Examples, fixtures and docs use a fake person such as Deniz Yılmaz, `deniz@example.com`. Real CVs, life documents, application history, emails, phone numbers and addresses never enter the repo. `backend/data/**` and `.env` files are gitignored, keep them so.
4. **Secrets stay in the vault.** API keys, tokens, passwords and `TPH_MASTER_KEY` never go to an AI prompt, a log line, a commit or the chat transcript. Ask the user to type secrets into the app or into `.env` themselves.
5. **Ask before changing a user's account.** Settings, providers, search schedule, sources, deleting data or users: describe the change and wait for a yes.
6. **Multi-user product.** Every per-person value (city, salary, target roles, excluded companies, writing style, server address of one person) comes from that user's settings or Search Profile. Hardcode none of it.
7. **Facts come from the Life Document.** Generated CVs and cover letters use only what the user's Hayat Belgesi says. Invent nothing.

## Helping a user install

Find out which path first: the **ready server** run by the maintainer, or **their own server**. The product runs on a desktop in Chrome or Edge. README section 2 is the source of truth for the steps.

### Ready server

Ask for: the server address, the invite code, the email they want to use.

1. Open `https://<domain>` in Chrome or Edge, register with invite code, email, name and a password of at least 8 characters.
2. Install the app: address bar install icon, or menu **Kaydet ve paylaş > Uygulamayı yükle**.
3. Extension from `https://<domain>/indir/eklenti.html`, per `extension/README.md`.
4. Claude Desktop: **Settings > Connectors > Add custom connector**, URL `https://<domain>/mcp`, OAuth fields empty, then sign in on the consent page. The user types their own password.
5. Walk through README section 2 in order: Sağlayıcılar, Hayat Belgesi, Başvuran bilgileri, CV.pdf, Arama Profili and Arama planı, Kaynaklar. The user types API keys and tokens into the app. CV.pdf matters: the ATS base score comes from it.
6. Done when the user presses **Ara** on Bugün and sees progress, and Claude Desktop lists today's jobs through the connector.

### Own server

Ask for: server IP or domain, SSH user, path to their SSH key file. Never ask for the key contents.

1. Server: Docker installed, ports 80 and 443 open, repo cloned to `~/techparkhunter`.
2. `cp backend/.env.example backend/.env`, `deploy/.env` with `DOMAIN=`. Fill `backend/.env` per README section 5, including `MCP_PUBLIC_URL`. Remind the user to back up `TPH_MASTER_KEY` off the server. Delete empty `DATA_DIR` and `DATABASE_URL` lines.
3. From the user's machine: `TPH_SSH=user@host TPH_SSH_KEY=<key path> deploy/sync.sh`. Done when it prints `Tamam: https://<domain>`.
4. Setup code: `cd ~/techparkhunter/deploy && docker compose exec api cat /app/data/setup_code.txt`. The first account becomes admin.
5. Invites from **Arkadaşlar** in the app sidebar.
6. Continue with the ready server steps.

### Before each step

- Show the command and what it changes. Run commands that touch a remote server or a user account only after the user agrees.
- `deploy/sync.sh` ships the committed HEAD only. Commit only when the user asks.
- Regenerating `TPH_MASTER_KEY` makes every stored secret unreadable. Keep the existing one.

## Troubleshooting

README section 8 covers a stuck "Sunucuya bağlanılıyor", the install button, the Claude Desktop connector, the extension, ATS scores that stay flat, the Claude usage limit and Indeed blocking server IPs. Health check: `curl -fsS https://<domain>/health` returns `{"status":"healthy"}`.
