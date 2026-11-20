# Prompt Vault

<p align="center">
  <img src="docs/assets/hero-banner.jpg" alt="Prompt Vault — Self-Hosted Prompt Library, Universal LLM Layer & 95% Clarity Engine" width="100%" />
</p>

**Self-hosted, standalone prompt library, universal LLM provider layer, Clarity Engine, and frontier model formatter.**

Licensed under the **Apache License 2.0**.

---

## Core Capabilities

1. **Categorized & Searchable Vault:** Store prompts with nested categories, tags, 1–5 ratings, full version history, and both keyword + vector semantic search.
2. **One-Click Copy & Fill-and-Copy:** Automatically detects `[BRACKETED FIELDS]` and `{{double_braces}}`, prefills from saved presets (e.g., *TCF Profile*), runs the **Profile Linter** and **Secret Scrubber**, and copies in under 5 seconds.
3. **Frontier Model Profiles (`Copy for`):** Instant, offline template rendering for **Claude** (XML tags), **ChatGPT** (Markdown headings + XML context), and **Gemini** (consistent XML), each citing official vendor docs in `/model-profiles/*.yaml`.
4. **Dual-Tab Prompt Builder:**
   - **Tab 1: Quick Form Builder:** Structured 8-field builder (*What should the AI do?*, *Role*, *Audience*, *Context*, *Output Format*, *Tone*, *Length*, *Example*, *Rules*) generating canonical 6-section prompts plus shorter and detailed variations.
   - **Tab 2: Interactive Clarity Engine (The 95% Rule):** Scores rough drafts across 8 weighted rubric dimensions and asks up to 3 multiple-choice clarifying questions per round until clarity reaches 95%+ (with no dimension below 80%).
5. **The Librarian Agent:** Auto-files Inbox prompts with category, tags, title, summary, detected variables, duplicate detection, and a one-line reasoning note.
6. **Universal Provider Layer & Policy Engine:** Connects to OpenAI, OpenRouter, Ollama (Local `/v1` and Ollama Cloud `/api`), LM Studio, NVIDIA NIM (Hosted & Self-Hosted), DeepSeek, and Custom endpoints. Includes **Local Only Mode** and one-click **"US frontier only"** provider policies.
7. **Lego Brick Chains & Model Arena:** Pre-seeded with two 4-step content systems (*Home Services* and *The Contractors Friend*), plus side-by-side Model Arena evaluation and Token/Cost Preview.
8. **Reach Everywhere:** Responsive PWA web app, Chrome/Firefox Manifest V3 Browser Extension (`/extension`), `vault` Python CLI & curses TUI (`/cli`), and read-only MCP Server (`/mcp`).

---

## Quick Start (One-Command Docker Install)

1. Generate your 32-byte master encryption key inside `./secrets/master.key` and copy `.env.example` to `.env`:
   ```bash
   mkdir -p secrets
   openssl rand -base64 32 > secrets/master.key
   chmod 600 secrets/master.key
   cp .env.example .env
   ```
2. Launch the stack:
   ```bash
   docker compose up -d
   ```
3. Open `https://localhost:8443` in your browser. On first start, the **Setup Wizard** prompts you to create the first Admin account (Argon2id + optional TOTP 2FA). No install ever ships with default credentials.

---

## Documentation

- [Agent Operating Rules (`AGENTS.md`)](AGENTS.md)
- [Architectural Decisions (`docs/decisions.md`)](docs/decisions.md)
- [Backup & Restore Guide (`docs/restore.md`)](docs/restore.md)
- [Adding a Frontier Model Profile (`docs/adding-a-profile.md`)](docs/adding-a-profile.md)
- [Developer & Agent Handoff Guide (`HANDOFF.md`)](HANDOFF.md)
