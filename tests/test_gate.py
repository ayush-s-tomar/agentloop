import io
import json
import sys
import types
import urllib.error

import pytest

from agent import gate


class _Resp:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode()

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _http_error(code, payload):
    return urllib.error.HTTPError("http://pv/v1/decide", code, "x", {}, io.BytesIO(json.dumps(payload).encode()))


def test_off_by_default_allows(monkeypatch):
    monkeypatch.delenv("PV_URL", raising=False)
    assert gate.permitted("web.fetch_page", {"url": "https://example.com"}) is True


def test_allow_lets_call_run(monkeypatch):
    monkeypatch.setenv("PV_URL", "http://pv")
    monkeypatch.setattr(gate.urllib.request, "urlopen", lambda *a, **k: _Resp({"decision": "allow"}))
    assert gate.permitted("web.fetch_page", {"url": "https://example.com"}) is True


@pytest.mark.parametrize("code,verdict", [(202, "require_approval"), (403, "block")])
def test_approval_and_block_stop_call(monkeypatch, code, verdict):
    monkeypatch.setenv("PV_URL", "http://pv")

    def boom(*a, **k):
        raise _http_error(code, {"decision": verdict})

    monkeypatch.setattr(gate.urllib.request, "urlopen", boom)
    assert gate.decide("web.fetch_page", {"url": "https://example.com"}) == verdict
    assert gate.permitted("web.fetch_page", {"url": "https://example.com"}) is False


def test_fail_closed_on_error(monkeypatch):
    monkeypatch.setenv("PV_URL", "http://pv")

    def down(*a, **k):
        raise OSError("connection refused")

    monkeypatch.setattr(gate.urllib.request, "urlopen", down)
    assert gate.permitted("web.fetch_page", {"url": "https://example.com"}) is False


@pytest.mark.parametrize("url", ["http://169.254.169.254/latest/meta-data/", "http://127.0.0.1:8000", "file:///etc/passwd", "http://10.0.0.5/x"])
def test_private_urls_rejected(url):
    assert gate.is_private_url(url) is True


def test_fetch_page_stops_when_gate_refuses(monkeypatch):
    sys.modules.setdefault("tavily", types.SimpleNamespace(TavilyClient=object))
    from agent import tools

    monkeypatch.setenv("PV_URL", "http://pv")
    monkeypatch.setattr(gate, "decide", lambda *a, **k: "require_approval")
    monkeypatch.setattr(gate, "is_private_url", lambda u: False)
    called = []
    monkeypatch.setattr(tools, "_get_client", lambda: called.append(1))
    assert tools.fetch_page("https://example.com") == ""
    assert called == []  # Tavily was never touched