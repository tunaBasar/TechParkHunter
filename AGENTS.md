# AGENTS.md

TechPark Hunter: a local desktop job search and application assistant. A loopback-only FastAPI backend, an Expo web app opened in a desktop browser window and connected to Claude Desktop over local stdio MCP, a form-filling engine and a Chrome/Edge extension. User-facing text is Turkish. Human docs: [README.md](README.md).

## Map

| Path | What |
|---|---|
| `backend/` | FastAPI server, Python 3.12, uv. Per-user data under `DATA_DIR/users/<id>/`. |
| `web/` | Expo web app, desktop only. Read `web/AGENTS.md` before editing. |
| `engine/` | Form-filling engine, TypeScript. Injected by the extension. |
| `extension/` | MV3 extension, WXT. |
| `scripts/local/` | Linux installer, desktop launcher and existing backup import. |
| `docs/api_contract.md` | API contract. Read before touching any endpoint. |
| `docs/gelistirme.md` | Make targets, adding a technopark site, Claude Desktop and its MCP tools. |
| `docs/agents/WORKER_RULES.md` | Internal rules for the maintainer's own worker agents. Read it when you change product code. |

## Commands

```bash
cd backend && uv sync && uv run pytest -q
cd web && npm install && npx tsc --noEmit && npx jest
cd engine && npm install && npm test
cd extension && npm install && npm test && npm run typecheck
make install-local
make run-local
cd backend && uv run uvicorn app.main:app --reload --port 8000
cd web && npx expo start --web
bash -n scripts/local/install.sh scripts/local/techparkhunter
```

Every change ends with the tests of the touched package green.

## Hard rules

These protect real people's job applications and accounts. They hold in code, tests, fixtures and in what you do on a user's machine.

1. **Submit stays human.** The user always presses every submit, apply or send button on a job form, email or message. The engine, the extension, the app, MCP tools and you fill and prepare only. There are no exceptions, and add none.
2. **Sensitive fields stay empty.** Passwords and Turkish national ID (TC) fields are never filled, stored or sent. Marketing checkboxes stay unchecked. Consent checkboxes belong to the user.
3. **Fake people only.** Examples, fixtures and docs use a fake person such as Deniz Yılmaz, `deniz@example.com`. Real CVs, life documents, application history, emails, phone numbers and addresses never enter the repo. `backend/data/**` and `.env` files are gitignored, keep them so.
4. **Secrets stay in the vault.** API keys, tokens, passwords and `TPH_MASTER_KEY` never go to an AI prompt, a log line, a commit or the chat transcript. Ask the user to type secrets into the app or into `.env` themselves.
5. **Ask before changing a user's account.** Settings, providers, search schedule, sources, deleting data or users: describe the change and wait for a yes.
6. **User-owned settings.** Every per-person value (city, salary, target roles, excluded companies, writing style, server address of one person) comes from that user's settings or Search Profile. Hardcode none of it.
7. **Facts come from the Life Document.** Generated CVs and cover letters use only what the user's Hayat Belgesi says. Invent nothing.

## Helping a user install

The supported installation path is a Linux desktop with a local backend. README section 2 is the source of truth. No remote server, domain, invite, registration, SSH or OAuth connector is required.

1. Check `uv`, Node.js 20+, npm and Chrome/Edge/Chromium locally. Explain that `make install-local` installs dependencies, builds web and extension artifacts and writes local desktop shortcuts. Preview with `bash scripts/local/install.sh --dry-run` when needed.
2. Run `make install-local` after installation approval, then `make run-local` or open the TechParkHunter shortcut. The launcher binds only to `127.0.0.1`, starting at port 8765 and selecting another free port if necessary. Read the actual URL from `DATA_DIR/server.json`, never assume the port is fixed.
3. Use the running app's `/indir/eklenti.html` page to install the unpacked Chrome/Edge extension. Its backend address must match the running local app. No login is required.
4. Explain that the app's Claude Desktop connection screen updates `claude_desktop_config.json` with a local stdio MCP entry, backing up an existing file and preserving unrelated entries. Ask before changing that configuration. Fully restart Claude Desktop afterwards. Entry point: `python -m app.mcp.stdio` in the backend environment.
5. Walk through README section 2: providers, Life Document, applicant information, CV.pdf, Search Profile and plan, sources. Users type their own provider secrets into the app. Ask before changing account settings.
6. Done when the desktop app opens, the user presses **Ara** and sees progress, and Claude Desktop lists jobs with local tools.

### Local data and safety

- Linux data defaults to `${XDG_DATA_HOME:-~/.local/share}/techparkhunter`, overridable by `DATA_DIR`. Optional environment settings are documented in `backend/.env.example`.
- Preserve the existing vault key. Without an explicit `TPH_MASTER_KEY`, it is generated as `secret.key` in the data directory. Back it up securely with the data. Never print it or include it in prompts.
- Import only an already available local backup, with the app stopped and user approval: `cd backend && uv run python ../scripts/local/import_server_backup.py /path/data.tar.gz`. The importer backs up existing local data first. Do not contact a remote host to retrieve a backup without a separate request and approval.
- Show commands and their effects before installation or user-data changes. Keep work local. Git writes require an explicit user request.

## Troubleshooting

README section 8 covers local startup, shortcuts, stdio MCP, extension addresses and ATS scores. Inspect `server.json` and `techparkhunter.log` in the data directory. Health checks use the actual loopback URL plus `/health`. The desktop-window launcher stops the backend it started when that window closes. If it falls back to a normal browser, stop the launcher process explicitly.
