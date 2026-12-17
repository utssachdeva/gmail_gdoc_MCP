from types import SimpleNamespace

import pytest
from googleapiclient.errors import HttpError

from mcp_productivity.errors import ErrorCode, ToolError
from mcp_productivity.providers.retry import map_http_error, with_retries


def _http_error(status: int) -> HttpError:
    resp = SimpleNamespace(status=status, reason="x")
    resp.get = lambda key, default=None: None
    return HttpError(resp, b'{"error":"x"}')


def test_map_404_doc() -> None:
    err = map_http_error(_http_error(404), doc_context=True)
    assert err.error_code == ErrorCode.DOC_NOT_FOUND


def test_map_403() -> None:
    err = map_http_error(_http_error(403))
    assert err.error_code == ErrorCode.PERMISSION_DENIED


def test_map_429() -> None:
    err = map_http_error(_http_error(429))
    assert err.error_code == ErrorCode.RATE_LIMITED
    assert err.retryable is True


def test_retries_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("mcp_productivity.providers.retry.time.sleep", lambda _s: None)
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _http_error(500)
        return "ok"

    assert with_retries(flaky) == "ok"
    assert calls["n"] == 3


def test_no_retry_on_400() -> None:
    with pytest.raises(ToolError) as ei:
        with_retries(lambda: (_ for _ in ()).throw(_http_error(400)))
    assert ei.value.error_code == ErrorCode.UPSTREAM_ERROR
    assert ei.value.retryable is False
