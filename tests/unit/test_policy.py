import pytest

from mcp_productivity.config import Settings
from mcp_productivity.errors import ErrorCode, ToolError
from mcp_productivity.policy import check_document_allowed, check_recipients


def test_blocked_recipient() -> None:
    s = Settings(blocked_recipients="bad@x.com")
    with pytest.raises(ToolError) as ei:
        check_recipients(to=["bad@x.com"], cc=[], bcc=[], settings=s)
    assert ei.value.error_code == ErrorCode.RECIPIENT_BLOCKED


def test_allowed_domains() -> None:
    s = Settings(allowed_recipient_domains="company.com")
    check_recipients(to=["a@company.com"], cc=[], bcc=[], settings=s)
    with pytest.raises(ToolError) as ei:
        check_recipients(to=["a@other.com"], cc=[], bcc=[], settings=s)
    assert ei.value.error_code == ErrorCode.RECIPIENT_BLOCKED


def test_doc_allowlist() -> None:
    s = Settings(allowed_doc_ids="doc1,doc2")
    check_document_allowed("doc1", s)
    with pytest.raises(ToolError) as ei:
        check_document_allowed("doc9", s)
    assert ei.value.error_code == ErrorCode.PERMISSION_DENIED


def test_allowlists_off() -> None:
    s = Settings()
    check_recipients(to=["anyone@anywhere.com"], cc=[], bcc=[], settings=s)
    check_document_allowed("any-doc", s)
