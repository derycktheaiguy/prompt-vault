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
   cd api && python -m pytest tests/test_vault.py -k test_all_model_profiles_validate_against_schema
   ```
   CI runs the same check and fails the build if any profile has no sources.

## Adding a Provider Preset

Provider presets are defined in `api/app/services/providers/presets.py`.
1. Add an entry with `name`, `adapter` (`openai_compatible` or `ollama_native`), `default_base_url`, `origin` (ISO country code, e.g., `US`, `CN`, `LOCAL`), and `is_local`.
2. Never hardcode model names inside the preset. Models are always discovered live via `list_models()`.

## Code Standards & Testing

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2. Run `python -m pytest` inside `api/`. Set `TEST_DATABASE_URL` to a throwaway PostgreSQL database to run the suite the way CI does (the tests drop every table, so never point it at real data).
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS. Run `npm run build` inside `web/`, and `npm run test:e2e` for the Playwright suite.
- **CI:** `.github/workflows/ci.yml` runs the backend suite against PostgreSQL 16, the frontend build, `pip-audit`, `npm audit`, and Trivy scans of both images on every push and pull request.

## Changing Python Dependencies

`api/requirements.txt` and `api/requirements-dev.txt` are generated lock files with exact versions and hashes. Edit `requirements.in` (runtime) or `requirements-dev.in` (tests and CI), then regenerate:

```bash
cd api
uv pip compile requirements.in --universal --python-version 3.12 --generate-hashes -o requirements.txt
uv pip compile requirements-dev.in --universal --python-version 3.12 --generate-hashes -o requirements-dev.txt
```

CI fails if a lock file does not match its `.in` file.

## Changing the Database Schema

Never edit tables by hand or call `create_all`. After changing a model in `api/app/models/__init__.py`, generate a migration and review it before committing:

```bash
cd api
DATABASE_URL=sqlite:///./_schema.db MASTER_KEY=dev python -m app.migrations upgrade
DATABASE_URL=sqlite:///./_schema.db MASTER_KEY=dev alembic revision --autogenerate -m "describe the change"
rm _schema.db
```

The test suite fails if a model and the migrations disagree.
- **Security:** Never commit `.env` or files inside `secrets/`.
