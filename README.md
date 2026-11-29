<p align="center">
  <img src="docs/assets/hero-banner.jpg" alt="Prompt Vault: self-hosted prompt library, universal LLM layer, and Clarity Engine" width="100%" />
</p>

<h1 align="center">Prompt Vault</h1>

<p align="center">
  A self-hosted prompt library with a universal LLM provider layer, a clarity scoring engine, and per-model formatting for Claude, ChatGPT, and Gemini.
</p>

<p align="center">
  <a href="https://github.com/derycktheaiguy/prompt-vault/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/derycktheaiguy/prompt-vault/actions/workflows/ci.yml/badge.svg" /></a>
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue.svg" /></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776AB.svg" />
  <img alt="FastAPI" src="https://img.shields.io/badge/api-FastAPI-009688.svg" />
  <img alt="React 18" src="https://img.shields.io/badge/web-React%2018-61DAFB.svg" />
  <img alt="PostgreSQL 16" src="https://img.shields.io/badge/db-PostgreSQL%2016-4169E1.svg" />
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#configuration">Configuration</a> ·
  <a href="#connect-your-tools">CLI, extension and MCP</a> ·
  <a href="#backups-and-upgrades">Backups</a> ·
  <a href="#security">Security</a> ·
  <a href="#development">Development</a>
</p>

---

## Why Prompt Vault

Good prompts get lost in chat histories, notes apps, and bookmarks. Prompt Vault keeps them in one place you control. It runs on your own machine with Docker, stores everything in your own PostgreSQL database, and never ships with default credentials.

## Features

- **Searchable library.** Nested categories, tags, 1 to 5 star ratings, full version history, and keyword plus vector search.
- **Fill and copy.** Detects `[BRACKETED FIELDS]` and `{{double_braces}}`, fills them from saved presets, runs the linter and secret scrubber, and copies the result.
- **Copy for a specific model.** Offline rendering for Claude (XML tags), ChatGPT (Markdown headings), and Gemini. Each profile in [`model-profiles/`](model-profiles) cites the vendor's official documentation.
- **Prompt Builder.** A structured quick form, plus an interactive Clarity Engine that scores a draft on 8 weighted dimensions and asks clarifying questions until it reaches 95%.
- **Librarian agent.** Files inbox prompts with a category, tags, title, summary, detected variables, duplicate check, and a one-line reason for each suggestion.
- **Any LLM provider.** OpenAI, OpenRouter, Ollama, LM Studio, NVIDIA NIM, DeepSeek, or any OpenAI-compatible endpoint. Provider policies include a Local Only Mode and a "US frontier only" preset.
- **Chains and Arena.** Multi-step prompt chains, and a side-by-side Model Arena with token and cost previews.
- **Works where you work.** Installable web app (PWA, network-only; no offline mode), a Manifest V3 browser extension, the `vault` CLI with a terminal UI, and a read-only MCP server for Claude Code and other MCP clients.

## Quick start

A new vault starts with default categories and no sample prompts, chains, or variable presets. This does not delete any content from existing vaults.

**You need:** Docker with the Compose plugin, Git, and OpenSSL.

1. Get the code:

   ```bash
   git clone https://github.com/derycktheaiguy/prompt-vault.git
   cd prompt-vault
   ```

2. Create the master encryption key and your environment file:

   ```bash
   mkdir -p secrets && chmod 700 secrets
   openssl rand -base64 32 > secrets/master.key
   chmod 640 secrets/master.key
   cp .env.example .env
   echo "SECRETS_GID=$(id -g)" >> .env
   ```

   The app's containers run as their own non-root user and read the key through your user's group, so the key is readable by you and the app, but not by other users. If you skip the `SECRETS_GID` line and your group ID isn't `1000`, the api stops at startup with a message saying how to fix it.

   The master key encrypts provider API keys, two-factor secrets, and backups. **Back it up somewhere safe.** If you lose it, that data cannot be recovered.

3. Open `.env` and replace the placeholder password in **both** `POSTGRES_PASSWORD` and `DATABASE_URL`. One way to generate a strong one:

   ```bash
   openssl rand -hex 24
   ```

4. Build and start the stack:

   ```bash
   docker compose up -d --build
   ```

   The first build takes a few minutes. `docker compose ps` should show every service as `healthy`.

5. Open <https://localhost:8443>. The setup wizard asks you to create the first Admin account.

6. Optional, but recommended: stop the browser's certificate warning by trusting the proxy's local certificate authority. Export it, then import `caddy-root.crt` into your operating system or browser as a trusted root certificate:

   ```bash
   docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
   ```

To also run a local Ollama container for fully offline models, use `docker compose --profile ollama up -d`.

### Add an AI provider

Sign in as an Admin and open **Settings → Providers & Security**. Add a provider with its base URL and API key. Keys are encrypted before they are stored, and the browser only ever sees a masked version such as `sk-...a1b2`. Models are discovered live from each provider, and the policy presets there (**All providers**, **US frontier only**, **Local only**) control which providers the app may call.

## Configuration

All settings live in `.env`. The ones you are most likely to change:

| Variable | Default | What it does |
| --- | --- | --- |
| `BIND_ADDRESS` | `127.0.0.1` | Host address the proxy listens on. Keep it on localhost, a LAN address, or a Tailscale address. |
| `HTTPS_PORT` / `HTTP_PORT` | `8443` / `8080` | Host ports for the web app. HTTP redirects to HTTPS. |
| `DOMAIN` | `localhost` | Hostname the proxy issues its certificate for, such as your Tailscale machine name. |
| `POSTGRES_PASSWORD`, `DATABASE_URL` | placeholder | Database credentials. Must match each other. |
| `SECURE_COOKIES` | `true` | Send session cookies over HTTPS only. Leave on. |
| `SECRETS_GID` | `1000` | Group that can read `secrets/master.key`. Set it to the output of `id -g`. |
| `AGENT_RATE_LIMIT_PER_MINUTE` | `20` | AI requests per user per minute. |
| `LOGIN_RATE_LIMIT_PER_MINUTE` | `10` | Sign-in attempts per IP address per minute. |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_LOCKOUT_MINUTES` | `5` / `15` | Failed sign-ins before an account is locked, and for how long. |
| `SESSION_TTL_HOURS` | `168` | How long a browser sign-in lasts. |
| `DEFAULT_DAILY_SPEND_CAP_USD` | `10.00` | Daily spending cap given to each new AI provider. |
| `BACKUP_HOUR_UTC` | `3` | Hour (UTC) after which the nightly backup runs. |
| `BACKUP_RETENTION_DAYS` | `14` | How long backups are kept. |

### Reaching it from your phone or another computer

Prompt Vault is built for private networks. Do not port-forward it to the internet. To reach it away from home, use [Tailscale](https://tailscale.com/) or WireGuard: set `BIND_ADDRESS` to the machine's Tailscale IP and `DOMAIN` to its Tailscale hostname, then run `docker compose up -d` again.

## Connect your tools

The CLI and browser extension sign in with a **personal access token**. Pick the smallest scope that does the job:

| Scope | Can do |
| --- | --- |
| `copy-only` | Browse and search prompts, and copy them. |
| `read` | Everything `copy-only` can, plus read all data and export. |
| `write` | Create and edit prompts, favorites, and inbox items, within your role. |

No token can manage providers, keys, users, policies, settings, or the audit log. Those always need an Admin signed in through the browser.

### Create a token

1. Sign in to the web app and open **Settings → Providers & Security**.
2. Under **Personal Access Tokens**, enter a name (one per device, such as "Laptop CLI"), pick a scope and an expiry, and click **Create token**.
3. Copy the token (`pv_pat_...`) right away and store it in a password manager. It is shown only once.

The same list shows each token's scope, expiry, and when it was last used. **Revoke** cuts a token off immediately. Tokens are stored hashed, so a lost token cannot be recovered, only replaced.

### `vault` CLI and terminal UI

```bash
pip install ./cli
vault config --url https://localhost:8443 --token pv_pat_your_token --ca-cert ./caddy-root.crt
```

The CLI always verifies the vault's HTTPS certificate, so it can't be fooled into sending your token to an impostor. `--ca-cert` points it at the local certificate authority you exported in Quick start step 6. You can skip it if your system already trusts that certificate, or set `VAULT_CA_CERT` instead. The token is kept in your system keychain when one is available.

| Command | What it does |
| --- | --- |
| `vault search "cold email"` | Search the library |
| `vault copy "Cold Email" --for claude` | Copy a prompt formatted for Claude, ChatGPT, Gemini, or `generic` |
| `vault fill "Cold Email"` | Fill in a prompt's variables interactively, then copy it |
| `vault add -f idea.txt -t "New idea"` | Send a file (or stdin) to the Inbox. Needs a `write` token. |
| `vault fav` | List favorites and their shortcut slots |
| `vault export --format markdown_single -o prompts.md` | Export the library. Needs a `read` token. |
| `vault tui` | Full-screen terminal browser |

The CLI copies to the clipboard with `wl-copy`, `xclip`, or `pbcopy`, whichever is installed.

### Browser extension

The extension saves highlighted text to your Inbox and inserts favorites straight into ChatGPT, Claude, and Gemini.

1. Open `chrome://extensions` (or `edge://extensions`), turn on **Developer mode**, click **Load unpacked**, and choose the `extension/` folder.
2. Click the Prompt Vault icon, enter your vault URL and a token, and save. The browser asks permission to reach your vault's address.
3. Right-click selected text and choose **Save selection to Prompt Vault Inbox**, or open the popup to insert a favorite.

Saving to the Inbox needs a `write` token. Inserting favorites works with `copy-only`. Trust the local certificate (Quick start step 6) first, or the extension cannot connect.

### MCP server (Claude Code and other MCP clients)

The read-only MCP server exposes `list_categories`, `list_favorites`, `search_prompts`, and `get_prompt`. It reads the database directly, so it runs inside the stack. Register it with Claude Code, replacing the path with where you cloned the repo:

```bash
claude mcp add prompt-vault -- docker compose -f /path/to/prompt-vault/docker-compose.yml \
  run --rm --no-deps -T -e PYTHONPATH=/app -v /path/to/prompt-vault/mcp:/mcp:ro api python /mcp/server.py
```

Other MCP clients can use the same command as a stdio server.

## Backups and upgrades

The worker writes an encrypted, full `pg_dump` backup every night and keeps 14 days of them. Copy them off the machine regularly:

```bash
docker compose cp worker:/backups ./vault-backups
```

The [backup and restore guide](docs/restore.md) covers taking a backup on demand, restoring, and moving to a new machine. CI restores a real backup on every push, so the procedure is tested.

**Upgrading** is `git pull` followed by `docker compose up -d --build`. Database migrations run automatically when the api starts.

### Upgrading from a build before November 2026

- **Proxy volumes.** The proxy now runs as a non-root user. Volumes created by an earlier build belong to root, so Caddy cannot write to them. Remove them once. Caddy then creates a new local certificate authority, which you need to trust again (Quick start step 6):

  ```bash
  docker compose down
  docker volume ls -q | grep -E '_caddy_(data|config)$' | xargs -r docker volume rm
  docker compose up -d --build
  ```

- **API tokens.** Scopes are now enforced. `vault add` needs a `write` token, and `vault export` needs `read`. Search, copy, fill, and listing favorites work with any scope.

## Security

- Argon2id password hashing, optional TOTP two-factor, and account lockout after repeated failures.
- HttpOnly, SameSite=Strict session cookies with CSRF protection on every state-changing request.
- Provider API keys encrypted at rest with AES-256-GCM. The browser only ever sees a masked key.
- Scoped, expiring, revocable personal access tokens, stored hashed. Admin actions never accept a token.
- Rate limits per user on AI calls and per IP on sign-in, plus a daily spending cap per provider.
- Role-based access: Viewer, Editor, and Admin.
- Imported prompt bodies are sanitized with DOMPurify before rendering, behind a strict Content Security Policy.
- Only the Caddy proxy publishes a port, bound to localhost by default. Every app container runs as non-root with all capabilities dropped and a read-only root filesystem. PostgreSQL sits on an internal-only Docker network with no internet access.
- Base images are pinned by digest, Python dependencies are pinned with hashes, and CI scans dependencies and images on every push.

To report a vulnerability privately, see [SECURITY.md](SECURITY.md).

## Project layout

| Path | What it holds |
| --- | --- |
| `api/` | FastAPI backend, SQLAlchemy models, Alembic migrations, services, and background worker |
| `web/` | React, TypeScript, Vite, and Tailwind front end |
| `extension/` | Manifest V3 browser extension |
| `cli/` | `vault` command-line tool and terminal UI |
| `mcp/` | Read-only MCP server |
| `model-profiles/` | Per-model formatting profiles and their JSON Schema |
| `proxy/` | Caddy reverse proxy image and configuration |
| `docs/` | Architecture decisions, backup and restore guide, and contributor docs |
| `.github/workflows/` | CI and signed release builds |

## Development

Run the API test suite:

```bash
cd api
python3.12 -m venv .venv && source .venv/bin/activate
pip install --require-hashes -r requirements.txt -r requirements-dev.txt
python -m pytest
```

Tests use a throwaway SQLite file by default. Set `TEST_DATABASE_URL` to a disposable PostgreSQL database to run them the way CI does. The tests drop every table, so never point it at real data.

Build the web app:

```bash
cd web
npm ci
npm run build
```

Run the end-to-end browser test. By default it starts the API on a throwaway SQLite database and the Vite dev server for you. Set `PV_E2E_URL=https://localhost:8443` to test a running Docker stack instead.

```bash
cd web
npx playwright install chromium
PV_E2E_PYTHON=../api/.venv/bin/python npm run test:e2e
```

CI ([`ci.yml`](.github/workflows/ci.yml)) runs the backend suite against PostgreSQL 16, a migration drift check, the web build, Playwright E2E, `pip-audit`, `npm audit`, and Trivy image scans on every push and pull request. Pushing a version tag such as `v1.2.3` runs [`release.yml`](.github/workflows/release.yml), which publishes signed images with SBOMs to GitHub Container Registry.

## Documentation

- [Backup and restore](docs/restore.md)
- [Adding a model profile](docs/adding-a-profile.md)
- [Architecture decisions](docs/decisions.md)
- [Contributing](CONTRIBUTING.md), including dependency and schema changes
- [Security policy](SECURITY.md)
- [Agent operating rules](AGENTS.md)

## License

Prompt Vault is released under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.
