import pytest
from pydantic import ValidationError

from mcp_productivity.models.docs import AppendDocInput
from mcp_productivity.models.email import SendEmailInput


def test_send_email_requires_to() -> None:
    with pytest.raises(ValidationError):
        SendEmailInput(to=[], subject="S", body="B")


def test_send_email_recipient_cap() -> None:
    many = [f"u{i}@x.com" for i in range(15)]
    with pytest.raises(ValidationError):
        SendEmailInput(to=many, cc=many[:6], subject="S", body="B")


def test_send_email_subject_length() -> None:
    with pytest.raises(ValidationError):
        SendEmailInput(to=["a@x.com"], subject="", body="B")
    with pytest.raises(ValidationError):
        SendEmailInput(to=["a@x.com"], subject="x" * 251, body="B")


def test_send_email_body_length() -> None:
    with pytest.raises(ValidationError):
        SendEmailInput(to=["a@x.com"], subject="S", body="")
    with pytest.raises(ValidationError):
        SendEmailInput(to=["a@x.com"], subject="S", body="x" * 50_001)


def test_send_email_dedupe() -> None:
    data = SendEmailInput(
        to=["A@X.com", "a@x.com"],
        subject="S",
        body="B",
    )
    assert data.to == ["a@x.com"]


def test_append_content_limits() -> None:
    with pytest.raises(ValidationError):
        AppendDocInput(document="abcdefghij", content="")
    with pytest.raises(ValidationError):
        AppendDocInput(document="abcdefghij", content="x" * 100_001)


def test_append_ok() -> None:
    data = AppendDocInput(document="abcdefghij", content="hello")
    assert data.separator == "newline"
    assert data.dry_run is False
