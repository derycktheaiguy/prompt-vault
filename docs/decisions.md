# Architectural Decisions Log (`docs/decisions.md`)

All decisions from Section 2 of `prompt-vault-build-recipe.md` have been confirmed with the project owner (Deryck Stidham) and locked in:

| # | Decision | Resolution | Status |
|---|----------|------------|--------|
| 1 | Users | Multi-user with roles: `Admin`, `Editor`, `Viewer` | DECIDED |
| 1a | License | Apache License 2.0, with `LICENSE` and `NOTICE` files in the repo root | DECIDED |
| 1b | First run | A setup wizard (`/api/auth/setup`) creates the first Admin and generates the master AES-256-GCM encryption key. No install ever ships with default credentials. | DECIDED |
| 1c | Model profiles at launch | Claude (`claude.yaml`), ChatGPT (`chatgpt.yaml`), Gemini (`gemini.yaml`). Validated against `model-profiles/schema.json`. | DECIDED |
| 1d | Provider policy default | All providers available by default, with one-click `"US frontier only"` and `"Local only"` presets | DECIDED |
| 2 | Where it runs | Any Linux, macOS, or Windows machine with Docker (`docker compose up -d`) | DECIDED |
| 3 | Remote access | Private network only (localhost, LAN, Tailscale, or WireGuard). Proxy binds to `127.0.0.1` by default. | DECIDED |
| 4 | Backend | Python 3.12+ with FastAPI, SQLAlchemy 2.0, Pydantic v2 | DECIDED |
| 5 | Frontend | React 18 with TypeScript, built with Vite, styled with Tailwind CSS | DECIDED |
| 6 | Database | PostgreSQL 16 with `pgvector` extension (and SQLite local/test compatibility) | DECIDED |
| 7 | Reverse proxy | Caddy 2.8 with internal TLS and strict security headers (CSP, HSTS, X-Content-Type-Options, Referrer-Policy) | DECIDED |
| 8 | Auto-filing behavior | Librarian suggests category, tags, title, summary, variables, and platform; owner approves (or auto-apply above configurable threshold, default `0.85`). | DECIDED |
| 9 | App name & brand colors | **Prompt Vault** — Dark theme: graphite/charcoal (`#141416`) with warm amber/copper accent (`#d97706`); Light theme: warm off-white (`#faf8f5`) with deep teal/amber accent. | DECIDED |
| 10 | Mobile | Responsive web app, installable as a PWA (`web/public/manifest.json`) | DECIDED |
| 11 | Prompt Builder UI | Dual-Tab design in `PromptBuilderModal.tsx`: **Tab 1: Quick Form Builder** (exact 8-field form from `Pasted image.png`) AND **Tab 2: Interactive Clarity Engine** (conversational 95% rubric across 8 weighted dimensions). | DECIDED |
