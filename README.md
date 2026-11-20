<p align="center">
  <img src="docs/assets/hero-banner.jpg" alt="Prompt Vault: self-hosted prompt library, universal LLM layer, and Clarity Engine" width="100%" />
</p>

<h1 align="center">Prompt Vault</h1>

<p align="center">
  A self-hosted prompt library with a universal LLM provider layer, a clarity scoring engine, and per-model formatting for Claude, ChatGPT, and Gemini.
</p>

<p align="center">
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue.svg" /></a>
  <img alt="Python 3.12" src="https://img.shields.io/badge/python-3.12-3776AB.svg" />
  <img alt="FastAPI" src="https://img.shields.io/badge/api-FastAPI-009688.svg" />
  <img alt="React" src="https://img.shields.io/badge/web-React%2018-61DAFB.svg" />
</p>

---

## Why Prompt Vault

Good prompts get lost in chat histories, notes apps, and bookmarks. Prompt Vault keeps them in one place you control. It runs on your own machine with Docker, stores everything in your own Postgres database, and never ships with default credentials.

## Features

- **Searchable library.** Nested categories, tags, 1 to 5 star ratings, full version history, and keyword plus vector search.
- **Fill and copy.** Detects `[BRACKETED FIELDS]` and `{{double_braces}}`, fills them from saved presets, runs the linter and secret scrubber, and copies the result.
- **Copy for a specific model.** Offline rendering for Claude (XML tags), ChatGPT (Markdown headings), and Gemini. Each profile in [`model-profiles/`](model-profiles) cites the vendor's official documentation.
- **Prompt Builder.** A structured quick form, plus an interactive Clarity Engine that scores a draft on 8 weighted dimensions and asks clarifying questions until it reaches 95%.
- **Librarian agent.** Files inbox prompts with a category, tags, title, summary, detected variables, duplicate check, and a one-line reason for each suggestion.
- **Any LLM provider.** OpenAI, OpenRouter, Ollama, LM Studio, NVIDIA NIM, DeepSeek, or any OpenAI-compatible endpoint. Provider policies include a Local Only Mode and a "US frontier only" preset.
- **Chains and Arena.** Multi-step prompt chains, and a side-by-side Model Arena with token and cost previews.
- **Works where you work.** Installable web app (PWA), a Manifest V3 browser extension, the `vault` CLI with a terminal UI, and a read-only MCP server for Claude Code and other MCP clients.

## Security

- Argon2id password hashing, optional TOTP two-factor, and account lockout after repeated failures.
- HttpOnly, SameSite=Strict session cookies with CSRF protection on every state-changing request.
- Provider API keys encrypted at rest with AES-256-GCM. The browser only ever sees a masked key.
- Scoped, expiring, revocable personal access tokens. `copy-only` can browse and copy prompts. `read` can also read everything and export. `write` can edit. No token can manage providers, keys, users, policies, settings or the audit log: those need an Admin login in the browser.
- Rate limits per user on AI calls and per IP on sign-in.
- Role-based access: Viewer, Editor, and Admin.
- Imported prompt bodies are sanitized with DOMPurify before rendering.
- Only the Caddy proxy publishes a port, bound to localhost by default. Every app container, the proxy included, runs as non-root with all capabilities dropped and a read-only root filesystem. PostgreSQL sits on an internal-only Docker network with no internet access.

To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Quick start

**Requirements:** Docker with the Compose plugin, and OpenSSL.

1. Create the master encryption key and your environment file:

   ```bash
   mkdir -p secrets
   openssl rand -base64 32 > secrets/master.key
   chmod 600 secrets/master.key
   cp .env.example .env
   ```

2. Edit `.env` and replace the placeholder Postgres password in both `POSTGRES_PASSWORD` and `DATABASE_URL`.

3. Start the stack:

   ```bash
   docker compose up -d
   ```

4. Open <https://localhost:8443>. The setup wizard asks you to create the first Admin account.

5. Optional: stop the browser's certificate warning by trusting the proxy's local certificate authority. Export it, then import `caddy-root.crt` into your browser or operating system trust store as a trusted root:

   ```bash
   docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt
   ```

To include a local Ollama container, run `docker compose --profile ollama up -d`.

### Upgrading from an earlier build

- **Proxy volumes.** The proxy now runs as a non-root user. Volumes created by an earlier build belong to root, so Caddy cannot write to them. Remove them once; Caddy creates a new local certificate authority, which you need to trust again (step 5):

  ```bash
  docker compose down
  docker volume ls -q | grep -E '_caddy_(data|config)$' | xargs -r docker volume rm
  docker compose up -d --build
  ```

- **API tokens.** Scopes are now enforced. The CLI's `vault add` and `vault fav` need a `write` token, and `vault export` needs `read`. Search and copy work with any scope.

## Project layout

| Path | What it holds |
| --- | --- |
| `api/` | FastAPI backend, SQLAlchemy models, services, and background worker |
| `web/` | React, TypeScript, Vite, and Tailwind front end |
| `extension/` | Manifest V3 browser extension |
| `cli/` | `vault` command-line tool and terminal UI |
| `mcp/` | Read-only MCP server |
| `model-profiles/` | Per-model formatting profiles and their JSON Schema |
| `proxy/` | Caddy reverse proxy configuration |
| `docs/` | Architecture decisions, restore guide, and contributor docs |

## Development

Run the API test suite:

```bash
cd api
python -m venv .venv && source .venv/bin/activate
pip install --require-hashes -r requirements.txt -r requirements-dev.txt
python -m pytest
```

CI (`.github/workflows/ci.yml`) runs the same suite against PostgreSQL 16 on every push, along with the web build, `pip-audit`, `npm audit`, and Trivy image scans. Tagged releases (`v1.2.3`) publish signed images with SBOMs (`.github/workflows/release.yml`).

Build the web app:

```bash
cd web
npm install
npm run build
```

Run the end-to-end browser test. By default it starts the API on a throwaway SQLite database and the Vite dev server for you. Set `PV_E2E_URL=https://localhost:8443` to test a running Docker stack instead.

```bash
cd web
npx playwright install chromium
PV_E2E_PYTHON=../api/.venv/bin/python npm run test:e2e
```

## Documentation

- [Architecture decisions](docs/decisions.md)
- [Backup and restore](docs/restore.md)
- [Adding a model profile](docs/adding-a-profile.md)
- [Contributing](CONTRIBUTING.md)
- [Agent operating rules](AGENTS.md)

## License

Prompt Vault is released under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.
