import urllib.request

import pytest

from cronbot import net


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Any test that forgets to mock the network fails loudly instead of going online."""

    def boom(*a, **k):
        raise AssertionError("real network access attempted in a test")

    monkeypatch.setattr(urllib.request, "urlopen", boom)


class FakeNet:
    """Programmable replacement for cronbot.net.fetch."""

    def __init__(self):
        self.routes: dict[str, net.Response | Exception] = {}
        self.calls: list[tuple[str, str]] = []

    def set(self, url, body="", status=200, headers=None, elapsed_ms=12):
        data = body if isinstance(body, bytes) else body.encode()
        self.routes[url] = net.Response(status, data, headers or {}, elapsed_ms, url)

    def fail(self, url, exc):
        self.routes[url] = exc

    def __call__(self, url, *, method="GET", **kw):
        self.calls.append((method, url))
        route = self.routes[url]
        if isinstance(route, Exception):
            raise route
        return route


@pytest.fixture
def fake(monkeypatch):
    fn = FakeNet()
    monkeypatch.setattr(net, "fetch", fn)
    return fn
