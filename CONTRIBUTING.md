# Contributing to Prompt Vault

Thank you for contributing to Prompt Vault! This project is licensed under the Apache License 2.0.

## Adding a Frontier Model Profile

Model profiles live in `/model-profiles/*.yaml` and describe the prompt structures documented by model vendors.

1. Copy an existing profile (e.g. `model-profiles/claude.yaml`) to `model-profiles/<profile-id>.yaml`.
2. Ensure every rule in `rules` and structural recommendation in `structure` cites an official vendor documentation URL in `sources`.
3. Update `last_verified` to today's date (`YYYY-MM-DD`).
4. Place any unverified community tips exclusively under the `community_tips` array so the UI labels them `"Community tip, unverified"`.
5. Validate your profile against `model-profiles/schema.json` by running:
   ```bash
   pytest api/tests/test_profiles.py
   ```

## Adding a Provider Preset

Provider presets are defined in `api/app/services/providers/presets.py`.
1. Add an entry with `name`, `adapter` (`openai_compatible` or `ollama_native`), `default_base_url`, `origin` (ISO country code, e.g., `US`, `CN`, `LOCAL`), and `is_local`.
2. Never hardcode model names inside the preset. Models are always discovered live via `list_models()`.

## Code Standards & Testing

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2. Run `pytest` inside `api/`.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS. Run `npm test` and `npm run build` inside `web/`.
- **Security:** Never commit `.env` or files inside `secrets/`.
