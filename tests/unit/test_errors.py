from mcp_productivity.errors import ErrorCode, ToolError, error_result, success_result


def test_tool_error_payload() -> None:
    err = ToolError(ErrorCode.DOC_NOT_FOUND, "missing")
    d = err.to_dict()
    assert d["status"] == "error"
    assert d["error_code"] == "DOC_NOT_FOUND"
    assert d["retryable"] is False
    assert "hint" in d


def test_rate_limited_retryable() -> None:
    err = ToolError(ErrorCode.RATE_LIMITED, "slow down")
    assert err.retryable is True


def test_success_and_error_results() -> None:
    ok = success_result({"status": "sent"})
    assert ok.is_error is False
    assert ok.structured_content["status"] == "sent"

    bad = error_result(ToolError(ErrorCode.VALIDATION_ERROR, "bad"))
    assert bad.is_error is True
    assert bad.structured_content["error_code"] == "VALIDATION_ERROR"
