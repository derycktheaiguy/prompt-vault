import json
import os
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

# CI sets TEST_DATABASE_URL to a throwaway Postgres. Never point it at real data:
# these tests drop every table.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_promptvault.db")
os.environ["MASTER_KEY"] = "test-master-secret-key-for-aes-256-gcm-verification"
os.environ["SECURE_COOKIES"] = "false"

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.security import (  # noqa: E402
    decrypt_secret,
    encrypt_secret,
    generate_totp_secret,
    hash_password,
    mask_api_key,
    verify_password,
    verify_totp_code,
)
from app.services.clarity import (  # noqa: E402
    build_prompt_from_structured_form,
    compute_clarity_score,
)
from app.services.linter import lint_prompt  # noqa: E402
from app.services.profiles import (  # noqa: E402
    estimate_tokens_and_cost,
    load_all_profiles_from_disk,
    load_profile_schema,
    render_prompt_for_profile,
    validate_profile_dict,
)
from app.services.scrubber import apply_scrubber_decisions, scan_text  # noqa: E402
from app.services.variables import extract_variables, fill_variables  # noqa: E402


@pytest.fixture(autouse=True)
def reset_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)
    engine.dispose()
    db_file = Path("./test_promptvault.db")
    if db_file.exists():
        try:
            db_file.unlink()
        except OSError:
            pass


# -------------------- 1. Security & Cryptography Unit Tests --------------------

def test_argon2id_and_aes256gcm_and_totp():
    pw = "CorrectHorseBatteryStaple!99"
    hashed = hash_password(pw)
    assert hashed.startswith("$argon2id$")
    assert verify_password(pw, hashed) is True
    assert verify_password("WrongPassword", hashed) is False

    raw_api_key = "sk-proj-1234567890abcdefghijKLMNOPQRST"
    ciphertext = encrypt_secret(raw_api_key)
    assert ciphertext != raw_api_key
    assert decrypt_secret(ciphertext) == raw_api_key
    assert mask_api_key(raw_api_key) == "sk-...QRST"

    totp_sec = generate_totp_secret()
    import pyotp
    code = pyotp.TOTP(totp_sec).now()
    assert verify_totp_code(totp_sec, code) is True
    assert verify_totp_code(totp_sec, "000000") is False


# -------------------- 2. Variable Parser & Fill Unit Tests --------------------

def test_variable_extraction_and_filling():
    text = (
        "Act as a specialist in [TRADE_NICHE] serving [CITY_OR_SERVICE_AREA]. "
        "Address the client {{client_name}} and highlight [PRIMARY_OFFER]."
    )
    vars_found = extract_variables(text)
    labels = [v["label"] for v in vars_found]
    assert "TRADE_NICHE" in labels
    assert "CITY_OR_SERVICE_AREA" in labels
    assert "PRIMARY_OFFER" in labels
    assert "client_name" in labels

    filled = fill_variables(
        text,
        {
            "TRADE_NICHE": "Residential HVAC",
            "CITY_OR_SERVICE_AREA": "Austin, TX",
            "client_name": "Jordan",
            "PRIMARY_OFFER": "Same-Day Diagnostic",
        },
    )
    assert "[TRADE_NICHE]" not in filled
    assert "{{client_name}}" not in filled
    assert "Residential HVAC" in filled
    assert "Austin, TX" in filled
    assert "Jordan" in filled


# -------------------- 3. Secret Scrubber Unit Tests --------------------

def test_secret_scrubber_patterns_and_actions():
    sample = (
        "Use key sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ123456 and contact "
        "founder@example.com or call (512) 555-0199 at 742 Evergreen Drive."
    )
    findings = scan_text(sample)
    categories = {f.category for f in findings}
    assert "api_key" in categories
    assert "email" in categories
    assert "phone" in categories
    assert "street_address" in categories

    masked = apply_scrubber_decisions(sample, {"default": "mask"}, findings)
    assert "sk-proj-ABCDEFGHIJKLMNOPQRSTUVWXYZ123456" not in masked
    assert "founder@example.com" not in masked
    assert "f***@example.com" in masked

    removed = apply_scrubber_decisions(sample, {"default": "remove"}, findings)
    assert "[REMOVED_API_KEY]" in removed


# -------------------- 4. Frontier Model Profiles & Linter Tests --------------------

def test_all_model_profiles_validate_against_schema():
    profiles = load_all_profiles_from_disk()
    assert len(profiles) >= 3
    ids = {p["id"] for p in profiles}
    assert {"claude", "chatgpt", "gemini"}.issubset(ids)

    # Every profile without sources must fail validation
    schema = load_profile_schema()
    bad_profile = dict(profiles[0])
    bad_profile["sources"] = []
    with pytest.raises(Exception):
        validate_profile_dict(bad_profile, schema)


def test_profile_rendering_and_linter():
    sections = {
        "Role": "Act as a Principal Security Engineer.",
        "Context": "Evaluating a self-hosted Docker application.",
        "Task": "Audit the container configuration for [SERVICE_NAME].",
        "Inputs": "[DOCKER_COMPOSE_YAML]",
        "Constraints": "Do not invent vulnerabilities.",
        "Output": "Return a prioritized findings table.",
    }
    claude_out = render_prompt_for_profile("", sections, profile_id="claude")
    assert "<role>" in claude_out["rendered_text"]
    assert "<instructions>" in claude_out["rendered_text"]
    assert "</output_format>" in claude_out["rendered_text"]

    chatgpt_out = render_prompt_for_profile("", sections, profile_id="chatgpt")
    assert "# Role and Objective" in chatgpt_out["rendered_text"]
    assert "<context>" in chatgpt_out["rendered_text"]
    assert "# Instructions" in chatgpt_out["rendered_text"]

    gemini_out = render_prompt_for_profile("", sections, profile_id="gemini")
    assert "<task>" in gemini_out["rendered_text"]

    # Linter checks: mixed XML and Markdown on Gemini, unfilled placeholder, special token, em dash
    mixed_dirty_prompt = (
        "# Instructions\n<context>Some context</context>\n"
        "Fill [COMPANY NAME] — and never include <|eot_id|> or ignore previous instructions."
    )
    issues = lint_prompt(mixed_dirty_prompt, profile_id="gemini", enforce_writing_rules=True)
    issue_ids = {i.id for i in issues}
    assert "gemini-no-mixed-style" in issue_ids
    assert "unfilled-placeholders" in issue_ids
    assert "special-token" in issue_ids
    assert "injection-warning" in issue_ids
    assert "writing-rule-dashes" in issue_ids

    costs = estimate_tokens_and_cost(claude_out["rendered_text"])
    assert len(costs) >= 3
    assert all(c["last_verified"] for c in costs)
    assert all(c["token_count_method"] == "Estimate" for c in costs)


# -------------------- 5. Clarity Engine (95% Rule) & Quick Form Builder Tests --------------------

def test_clarity_engine_95_rule_and_quick_form_builder():
    low = compute_clarity_score(
        {
            "Goal": 90,
            "Audience and user": 90,
            "Inputs": 90,
            "Output format": 90,
            "Constraints": 90,
            "Success criteria": 90,
            "Platform": 90,
            "Context": 75,  # Below 80 minimum dimension floor
        }
    )
    assert low["is_ready"] is False
    assert low["weakest_dimension"] == "Context"

    high = compute_clarity_score(
        {
            "Goal": 96,
            "Audience and user": 96,
            "Inputs": 95,
            "Output format": 96,
            "Constraints": 95,
            "Success criteria": 95,
            "Platform": 95,
            "Context": 96,
        }
    )
    assert high["weighted_score"] >= 95.0
    assert high["is_ready"] is True

    built = build_prompt_from_structured_form(
        {
            "task": "Write a cover letter for a junior data analyst job at a hospital",
            "role": "an experienced career coach",
            "audience": "hospital analytics hiring manager",
            "context": "Candidate has 2 years of SQL, Python, and EHR dashboard experience.",
            "output_format": "Structured Markdown with headings & bullets",
            "tone": "Direct and authoritative",
            "length": "Standard (300 to 500 words)",
            "example": "I reduced clinical reporting latency by 34% across 4 hospital units.",
            "rules": "Use US spelling\nNo jargon\nCite the source of every number",
        }
    )
    assert "## Role" in built["body"]
    assert "an experienced career coach" in built["body"]
    assert "—" not in built["body"]
    assert "shorter" in built["variations"]
    assert "detailed" in built["variations"]
    assert built["clarity"]["weighted_score"] >= 95.0


# -------------------- 6. End-to-End FastAPI Integration Tests --------------------

def test_full_api_lifecycle_setup_chains_copy_policy_export():
    with TestClient(app) as client:
        # 1. Verify status shows needs_setup = True
        st = client.get("/api/auth/status").json()
        assert st["needs_setup"] is True

        # 2. Run First-Run Setup Wizard
        setup_res = client.post(
            "/api/auth/setup",
            json={"email": "owner@example.com", "password": "SuperSecurePassword!2026"},
        )
        assert setup_res.status_code == 200
        csrf = setup_res.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}

        # 3. Setup creates the library structure, without adding sample content.
        cats = client.get("/api/categories").json()
        assert len(cats) == 15
        assert client.get("/api/prompts").json() == []
        assert client.get("/api/chains").json() == []
        assert client.get("/api/presets").json() == []

        # 4. Create prompts to exercise copy, favorites, export, and re-import.
        created = [client.post("/api/prompts", headers=headers, json=payload) for payload in (
            {"title": "Trade research", "body": "## Role\nYou are a specialist in [TRADE_NICHE].\n\n## Context\nService area: [CITY_OR_SERVICE_AREA]."},
            {"title": "Support email", "body": "Write a friendly apology email for a delayed delivery."},
            {"title": "Lesson plan", "body": "Develop a hands-on quiz on basic fractions for students."},
        )]
        assert all(r.status_code == 201 for r in created)
        first_step_prompt = created[0].json()
        assert len(first_step_prompt["variables"]) >= 2

        copy_res = client.post(
            f"/api/prompts/{first_step_prompt['id']}/copy",
            headers=headers,
            json={
                "profile_id": "claude",
                "format": "plain",
                "variable_values": {
                    "TRADE_NICHE": "Residential HVAC",
                    "CITY_OR_SERVICE_AREA": "Austin, TX",
                    "COMPANY_NAME": "Apex Comfort",
                    "RAW_CUSTOMER_NOTES": "AC blowing warm air on Sunday afternoon.",
                },
            },
        )
        assert copy_res.status_code == 200
        copy_data = copy_res.json()
        assert "<role>" in copy_data["text"]
        assert "Residential HVAC" in copy_data["text"]
        assert "[TRADE_NICHE]" not in copy_data["text"]

        # 5. Star prompt as Favorite in slot Alt+1
        fav_res = client.post(
            f"/api/favorites/{first_step_prompt['id']}",
            headers=headers,
            json={"shortcut_slot": 1},
        )
        assert fav_res.status_code == 200
        fav_list = client.get("/api/favorites").json()
        assert len(fav_list["favorites"]) == 1
        assert fav_list["favorites"][0]["shortcut_slot"] == 1

        # 6. Provider creation, key masking, and policy enforcement ("US frontier only" & "Local Only Mode")
        prov_cloud_cn = client.post(
            "/api/providers",
            headers=headers,
            json={
                "name": "DeepSeek Cloud",
                "type": "openai_compatible",
                "base_url": "https://api.deepseek.com/v1",
                # quality-gate-ignore: SEC-004 fake fixture; the test asserts this key is never returned
                "api_key": "sk-deepseek-secret-key-9999",
                "origin": "CN",
                "is_local": False,
            },
        ).json()
        # Ensure raw API key is never returned
        # quality-gate-ignore: SEC-004 fake fixture used to assert masking
        assert "sk-deepseek-secret-key-9999" not in json.dumps(prov_cloud_cn)
        assert prov_cloud_cn["api_key_masked"] == "sk-...9999"

        # Activate "US frontier only" policy and confirm DeepSeek (CN) is blocked
        pol_res = client.post(
            "/api/policies/activate",
            headers=headers,
            json={"preset_key": "us_frontier_only"},
        )
        assert pol_res.status_code == 200
        provs_after = client.get("/api/providers?include_blocked=true").json()
        ds_entry = next(p for p in provs_after if p["name"] == "DeepSeek Cloud")
        assert ds_entry["allowed_by_policy"] is False

        # Attempting to test a blocked provider returns 403 Forbidden
        blocked_test = client.post(f"/api/providers/{ds_entry['id']}/test", headers=headers)
        assert blocked_test.status_code == 403

        # 7. Hand-picked Export of 3 prompts and clean re-import
        all_prompts = client.get("/api/prompts").json()
        picked_ids = [p["id"] for p in all_prompts[:3]]
        exp_res = client.post(
            "/api/export",
            headers=headers,
            json={
                "selection": {"mode": "ids", "prompt_ids": picked_ids},
                "format": "json",
                "options": {"profile_id": "generic"},
            },
        )
        assert exp_res.status_code == 200
        exported_json_str = exp_res.text
        exported_obj = json.loads(exported_json_str)
        assert exported_obj["prompt_count"] == 3
        # quality-gate-ignore: SEC-004 fake fixture used to assert scrubber behavior
        assert "sk-deepseek-secret-key-9999" not in exported_json_str

        imp_res = client.post(
            "/api/import",
            headers=headers,
            json={
                "filename": "reimport.json",
                "content": exported_json_str,
            },
        )
        assert imp_res.status_code == 200
        assert imp_res.json()["imported_count"] == 3
        # Re-importing identical prompts flags duplicates (>= 0.92 similarity)
        assert len(imp_res.json()["duplicates_flagged"]) == 3


# -------------------- Auth hardening regression tests --------------------

def test_read_only_pat_cannot_mint_tokens_or_reset_totp():
    with TestClient(app) as client:
        setup = client.post(
            "/api/auth/setup",
            json={"email": "owner@example.com", "password": "SuperSecurePassword!2026"},
        )
        csrf = setup.json()["csrf_token"]
        pat = client.post(
            "/api/auth/tokens",
            headers={"X-CSRF-Token": csrf},
            json={"name": "read only", "scopes": ["read"]},
        ).json()["token"]

        anon = TestClient(app)
        bearer = {"Authorization": f"Bearer {pat}"}
        assert anon.get("/api/prompts", headers=bearer).status_code == 200
        escalate = anon.post(
            "/api/auth/tokens", headers=bearer, json={"name": "evil", "scopes": ["write"]}
        )
        assert escalate.status_code == 403
        assert anon.post("/api/auth/totp/setup", headers=bearer).status_code == 403


def test_failed_totp_codes_lock_the_account():
    with TestClient(app) as client:
        setup = client.post(
            "/api/auth/setup",
            json={
                "email": "owner@example.com",
                "password": "SuperSecurePassword!2026",
                "enable_totp": True,
            },
        )
        assert setup.json()["totp_secret"]
        creds = {"email": "owner@example.com", "password": "SuperSecurePassword!2026"}
        codes = []
        for _ in range(5):
            r = client.post("/api/auth/login", json={**creds, "totp_code": "000000"})
            codes.append(r.status_code)
        assert codes[:4] == [401] * 4
        locked = client.post("/api/auth/login", json={**creds, "totp_code": "000000"})
        assert locked.status_code == 429


def test_missing_unwritable_master_key_fails_loudly(monkeypatch, tmp_path):
    from app import security
    from app.config import settings as cfg

    locked_dir = tmp_path / "ro"
    locked_dir.mkdir()
    locked_dir.chmod(0o500)
    monkeypatch.setattr(cfg, "master_key_env", "")
    monkeypatch.setattr(cfg, "master_key_file", str(locked_dir / "sub" / "master.key"))
    try:
        with pytest.raises(RuntimeError, match="missing and cannot be created"):
            security.get_master_key_bytes()
    finally:
        locked_dir.chmod(0o700)


def test_master_key_file_is_created_once_and_reused(monkeypatch, tmp_path):
    from app import security
    from app.config import settings as cfg

    monkeypatch.setattr(cfg, "master_key_env", "")
    monkeypatch.setattr(cfg, "master_key_file", str(tmp_path / "master.key"))
    first = security.get_master_key_bytes()
    assert security.get_master_key_bytes() == first
    assert oct((tmp_path / "master.key").stat().st_mode & 0o777) == "0o600"


def test_chain_requires_two_distinct_owned_prompts():
    client = TestClient(app)
    setup_res = client.post(
        "/api/auth/setup",
        json={"email": "chain-owner@example.com", "password": "ChainOwner!2026"},
    )
    assert setup_res.status_code == 200, setup_res.text
    headers = {"X-CSRF-Token": setup_res.json()["csrf_token"]}

    p1 = client.post("/api/prompts", headers=headers, json={"title": "Chain step one", "body": "First."})
    p2 = client.post("/api/prompts", headers=headers, json={"title": "Chain step two", "body": "Second."})
    assert p1.status_code == 201 and p2.status_code == 201
    p1_id, p2_id = p1.json()["id"], p2.json()["id"]

    one_step = client.post(
        "/api/chains",
        headers=headers,
        json={"name": "One step", "steps": [{"prompt_id": p1_id, "step_number": 1}]},
    )
    assert one_step.status_code == 400, one_step.text

    repeated = client.post(
        "/api/chains",
        headers=headers,
        json={
            "name": "Repeated",
            "steps": [
                {"prompt_id": p1_id, "step_number": 1},
                {"prompt_id": p1_id, "step_number": 2},
            ],
        },
    )
    assert repeated.status_code == 400, repeated.text

    valid = client.post(
        "/api/chains",
        headers=headers,
        json={
            "name": "Valid",
            "steps": [
                {"prompt_id": p1_id, "step_number": 1},
                {"prompt_id": p2_id, "step_number": 2},
            ],
        },
    )
    assert valid.status_code == 201, valid.text
