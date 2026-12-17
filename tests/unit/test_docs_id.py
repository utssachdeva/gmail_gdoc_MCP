import pytest

from mcp_productivity.docs_id import document_url, extract_document_id
from mcp_productivity.errors import ErrorCode, ToolError


@pytest.mark.parametrize(
    "value,expected",
    [
        ("1AbCdefghijklmnopqr", "1AbCdefghijklmnopqr"),
        (
            "https://docs.google.com/document/d/1AbCdefghijklmnopqr/edit",
            "1AbCdefghijklmnopqr",
        ),
        (
            "https://docs.google.com/document/d/1AbCdefghijklmnopqr/edit?usp=sharing",
            "1AbCdefghijklmnopqr",
        ),
        (
            "http://docs.google.com/document/d/1AbCdefghijklmnopqr/preview",
            "1AbCdefghijklmnopqr",
        ),
        (
            "https://www.docs.google.com/document/d/1AbCdefghijklmnopqr/",
            "1AbCdefghijklmnopqr",
        ),
    ],
)
def test_extract_document_id_ok(value: str, expected: str) -> None:
    assert extract_document_id(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "   ",
        "https://docs.google.com/spreadsheets/d/abc/edit",
        "https://docs.google.com/presentation/d/abc/edit",
        "https://drive.google.com/drive/folders/abc",
        "https://example.com/not-a-doc",
        "short",
        "https://docs.google.com/document/d/",
    ],
)
def test_extract_document_id_bad(value: str) -> None:
    with pytest.raises(ToolError) as ei:
        extract_document_id(value)
    assert ei.value.error_code == ErrorCode.VALIDATION_ERROR


def test_document_url() -> None:
    assert document_url("abc123XYZ_") == "https://docs.google.com/document/d/abc123XYZ_/edit"
