import pytest

from mcp_productivity.errors import ErrorCode, ToolError
from mcp_productivity.ratelimit import RateLimiter


def test_rate_limit_trips() -> None:
    lim = RateLimiter()
    lim.check("t", 2)
    lim.check("t", 2)
    with pytest.raises(ToolError) as ei:
        lim.check("t", 2)
    assert ei.value.error_code == ErrorCode.RATE_LIMITED
    assert ei.value.retryable is True
