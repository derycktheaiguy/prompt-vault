import pytest


@pytest.fixture(autouse=True)
def reset_rate_limits():
    """Each test starts with empty rate-limit counters."""
    from app.security.ratelimit import limiter

    limiter.reset()
    yield
    limiter.reset()
