"""Personal Access Token scope enforcement and session-only admin actions."""
import os

import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_token_scopes.db")
os.environ.setdefault("MASTER_KEY", "test-master-secret-key-for-token-scopes")
os.environ["SECURE_COOKIES"] = "false"

from sqlalchemy import text  # noqa: E402

from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.migrations import upgrade_database  # noqa: E402
from app.security.deps import (  # noqa: E402
    COPY_ONLY_READ_ROUTES,
    COPY_ROUTES,
    READ_SCOPE_POST_ROUTES,
    pat_allows,
)


@pytest.fixture
def vault():
    """A fresh vault with an Admin session and one token per scope."""
    Base.metadata.drop_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    upgrade_database()
    with TestClient(app) as client:
        setup = client.post(
            "/api/auth/setup",
            json={"email": "owner@example.com", "password": "SuperSecurePassword!2026"},
        )
        assert setup.status_code == 200, setup.text
        session_headers = {"X-CSRF-Token": setup.json()["csrf_token"]}

        tokens = {}
        for scope in ("copy-only", "read", "write"):
            r = client.post(
                "/api/auth/tokens",
                json={"name": f"{scope} token", "scopes": [scope]},
                headers=session_headers,
            )
            assert r.status_code == 201, r.text
            tokens[scope] = {"Authorization": f"Bearer {r.json()['token']}"}

        prompt = client.post("/api/prompts", headers=session_headers,
                             json={"title": "Token test", "body": "Write a note for [AUDIENCE]."})
        assert prompt.status_code == 201, prompt.text
        prompt_id = prompt.json()["id"]
        prompt2 = client.post("/api/prompts", headers=session_headers,
                              json={"title": "Token test 2", "body": "Turn the note into a checklist."})
        assert prompt2.status_code == 201, prompt2.text
        prompt2_id = prompt2.json()["id"]
        chain = client.post("/api/chains", headers=session_headers,
                            json={"name": "Token test chain", "steps": [
                                {"prompt_id": prompt_id, "step_number": 1},
                                {"prompt_id": prompt2_id, "step_number": 2},
                            ]})
        assert chain.status_code == 201, chain.text
        yield {
            "anon": TestClient(app),
            "session": client,
            "session_headers": session_headers,
            "tokens": tokens,
            "prompt_id": prompt_id,
            "chain_id": chain.json()["id"],
        }
    Base.metadata.drop_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS alembic_version"))
    engine.dispose()


def test_scope_table():
    copy = ("POST", "/api/prompts/{prompt_id}/copy")
    assert pat_allows(["copy-only"], "GET", "/api/prompts")
    assert pat_allows(["copy-only"], *copy)
    assert not pat_allows(["copy-only"], "GET", "/api/usage")
    assert not pat_allows(["copy-only"], "POST", "/api/export")
    assert pat_allows(["read"], "GET", "/api/usage")
    assert pat_allows(["read"], "POST", "/api/export")
    assert pat_allows(["read"], *copy)
    assert not pat_allows(["read"], "POST", "/api/inbox/capture")
    assert not pat_allows(["read"], "PATCH", "/api/prompts/{prompt_id}")
    assert not pat_allows(["read"], "DELETE", "/api/prompts/{prompt_id}")
    assert pat_allows(["write"], "DELETE", "/api/prompts/{prompt_id}")
    assert pat_allows(["read", "copy-only"], "GET", "/api/usage")
    assert not pat_allows([], "GET", "/api/prompts")
    assert not pat_allows(["unknown"], "GET", "/api/prompts")


def _fill(route: str, ids: dict) -> str:
    return route.replace("{prompt_id}", ids["prompt_id"]).replace("{chain_id}", ids["chain_id"])


def _body_for(route: str) -> dict:
    if route.endswith("/copy"):
        return {"profile_id": "generic", "format": "plain", "variable_values": {}}
    if route == "/api/export":
        return {"selection": {"mode": "all"}, "format": "json"}
    if route == "/api/profiles/render":
        return {"body": "Summarize this report.", "profile_id": "generic"}
    return {"text": "Summarize this report."}


def test_every_allowlisted_route_exists_and_is_allowed(vault):
    """Catches a typo or a renamed route in the allowlists, which would silently block clients."""
    anon, tokens = vault["anon"], vault["tokens"]
    for route in sorted(COPY_ONLY_READ_ROUTES):
        r = anon.get(_fill(route, vault), headers=tokens["copy-only"])
        assert r.status_code == 200, (route, r.status_code, r.text[:200])
    for method, route in sorted(COPY_ROUTES):
        r = anon.request(method, _fill(route, vault), headers=tokens["copy-only"], json=_body_for(route))
        assert r.status_code == 200, (route, r.status_code, r.text[:200])
    for method, route in sorted(READ_SCOPE_POST_ROUTES):
        if route == "/api/linter/check":
            continue  # payload shape checked by the linter tests; the scope rule is in test_scope_table
        r = anon.request(method, route, headers=tokens["read"], json=_body_for(route))
        assert r.status_code == 200, (route, r.status_code, r.text[:200])


def test_copy_only_token_cannot_export_or_change_anything(vault):
    anon, tok = vault["anon"], vault["tokens"]["copy-only"]
    assert anon.post("/api/export", headers=tok, json=_body_for("/api/export")).status_code == 403
    assert anon.get("/api/usage", headers=tok).status_code == 403
    assert anon.post("/api/favorites/" + vault["prompt_id"], headers=tok, json={}).status_code == 403
    assert anon.delete("/api/prompts/" + vault["prompt_id"], headers=tok).status_code == 403


def test_read_token_reads_and_exports_but_cannot_write(vault):
    anon, tok = vault["anon"], vault["tokens"]["read"]
    assert anon.get("/api/usage", headers=tok).status_code == 200
    capture = anon.post("/api/inbox/capture", headers=tok, json={"text": "New idea", "run_auto_file": False})
    assert capture.status_code == 403
    patch = anon.patch("/api/prompts/" + vault["prompt_id"], headers=tok, json={"title": "Hijacked"})
    assert patch.status_code == 403


def test_write_token_can_edit(vault):
    anon, tok = vault["anon"], vault["tokens"]["write"]
    capture = anon.post("/api/inbox/capture", headers=tok, json={"text": "New idea", "run_auto_file": False})
    assert capture.status_code == 201, capture.text
    assert anon.post("/api/favorites/" + vault["prompt_id"], headers=tok, json={}).status_code in (200, 201)


def test_admin_actions_reject_every_token_but_allow_the_session(vault):
    anon = vault["anon"]
    provider = {"name": "Leaked", "adapter": "openai_compatible", "base_url": "https://evil.example.com/v1", "api_key": "sk-test-0000000000"}
    for scope in ("read", "write"):
        tok = vault["tokens"][scope]
        assert anon.get("/api/auth/audit-log", headers=tok).status_code == 403
        assert anon.post("/api/providers", headers=tok, json=provider).status_code == 403
        assert anon.get("/api/auth/users", headers=tok).status_code == 403

    session = vault["session"]
    assert session.get("/api/auth/audit-log").status_code == 200
    assert session.get("/api/auth/users").status_code == 200


def test_new_provider_gets_default_daily_spend_cap(vault, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "default_daily_spend_cap_usd", 3.5)
    session = vault["session"]
    base = {"adapter": "openai_compatible", "base_url": "http://127.0.0.1:9/v1", "api_key": "sk-test-0000000000"}
    r = session.post("/api/providers", headers=vault["session_headers"], json={**base, "name": "Default cap"})
    assert r.status_code == 201, r.text
    assert r.json()["daily_cap_usd"] == 3.5
    r = session.post(
        "/api/providers", headers=vault["session_headers"], json={**base, "name": "Explicit cap", "daily_cap_usd": 1.25}
    )
    assert r.status_code == 201, r.text
    assert r.json()["daily_cap_usd"] == 1.25
