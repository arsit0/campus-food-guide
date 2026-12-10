import httpx
import pytest


@pytest.fixture(autouse=True)
def prohibit_real_http(monkeypatch):
    """All automated tests must explicitly inject a transport; never call real WeChat."""
    def blocked(*args, **kwargs):
        raise AssertionError('Real HTTP is disabled in automated tests')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', blocked)
