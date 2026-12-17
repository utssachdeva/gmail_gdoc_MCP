import base64

from mcp_productivity.mime import build_raw_message


def test_build_raw_message_roundtrip() -> None:
    raw = build_raw_message(
        sender="me@example.com",
        to=["a@x.com"],
        cc=["c@x.com"],
        bcc=["b@x.com"],
        subject="Hello 世界",
        body="Body text",
        body_format="text",
        reply_to="reply@x.com",
    )
    # pad for decode
    padded = raw + "=" * (-len(raw) % 4)
    decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
    text = decoded.decode("utf-8", errors="replace")
    assert "a@x.com" in text
    assert "c@x.com" in text
    assert "b@x.com" in text
    assert "Reply-To: reply@x.com" in text
    # Body may be CTE base64 inside the MIME part
    assert "Body text" in text or "Qm9keSB0ZXh0" in text



def test_html_content_type() -> None:
    raw = build_raw_message(
        sender="me@example.com",
        to=["a@x.com"],
        cc=[],
        bcc=[],
        subject="S",
        body="<p>Hi</p>",
        body_format="html",
    )
    padded = raw + "=" * (-len(raw) % 4)
    decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    assert "text/html" in decoded
