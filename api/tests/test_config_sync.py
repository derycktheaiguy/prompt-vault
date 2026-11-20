"""Every setting documented in .env.example must reach a container through docker-compose.yml.

A variable that is documented but never passed through does nothing, which is
worse than not documenting it: people change it and nothing happens.
"""
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_EXAMPLE = REPO_ROOT / ".env.example"
COMPOSE = REPO_ROOT / "docker-compose.yml"


@pytest.mark.skipif(not (ENV_EXAMPLE.exists() and COMPOSE.exists()), reason="needs the full repository checkout")
def test_every_env_example_variable_is_used_by_compose():
    keys = [
        line.split("=", 1)[0].strip()
        for line in ENV_EXAMPLE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#") and "=" in line
    ]
    compose = COMPOSE.read_text(encoding="utf-8")
    unused = [k for k in keys if not re.search(r"\$\{" + re.escape(k) + r"(?=[:}?-])", compose)]
    assert not unused, f"Documented in .env.example but never passed by docker-compose.yml: {unused}"
