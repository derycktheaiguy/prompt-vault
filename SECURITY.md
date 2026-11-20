# Security Policy

## Supported Versions

Only the latest minor release of Prompt Vault receives security patches.

| Version | Supported |
| ------- | --------- |
| 1.x     | Yes       |

## Reporting a Vulnerability

**Do not open a public GitHub issue for security vulnerabilities.**

To report a security issue privately:
1. Use GitHub's **Report a vulnerability** tab under the repository's **Security -> Advisories** section.
2. Provide a clear description of the vulnerability, steps to reproduce, and any affected components (`api`, `web`, `proxy`, `extension`, `cli`, or `mcp`).

### Response Commitment
- **Acknowledgement:** Within 48 hours of receipt.
- **Triage & Severity Assessment:** Within 5 business days.
- **Patch & Coordinated Disclosure:** Critical and High vulnerabilities are patched within 14 days of confirmation.

## Security Architecture Highlights
- Argon2id password hashing + encrypted TOTP secrets (`AES-256-GCM`).
- Master encryption key loaded exclusively from Docker secrets (`secrets/master.key`), never stored in the database or committed to version control.
- Provider API keys are encrypted at rest with AES-256-GCM and masked (`sk-...a1b2`) in all responses.
- Strict Content Security Policy (CSP), HSTS, `X-Content-Type-Options: nosniff`, and `Referrer-Policy` enforced at the Caddy reverse proxy.
- Untrusted Markdown in prompt bodies is sanitized with DOMPurify before rendering.
- All containers run as non-root users with `cap_drop: [ALL]` and `no-new-privileges:true`.
