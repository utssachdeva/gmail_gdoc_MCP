"""RFC 2822 message construction and Gmail base64url encoding."""

from __future__ import annotations

import base64
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid


def build_raw_message(
    *,
    sender: str,
    to: list[str],
    cc: list[str],
    bcc: list[str],
    subject: str,
    body: str,
    body_format: str = "text",
    reply_to: str | None = None,
) -> str:
    subtype = "html" if body_format == "html" else "plain"
    msg = MIMEText(body, subtype, "utf-8")


    msg["To"] = ", ".join(to)
    if cc:
        msg["Cc"] = ", ".join(cc)
    # Include Bcc in the MIME for Gmail raw; Gmail strips it from visible headers on delivery.
    if bcc:
        msg["Bcc"] = ", ".join(bcc)
    msg["From"] = formataddr(("", sender))
    msg["Subject"] = Header(subject, "utf-8").encode()
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid()
    if reply_to:
        msg["Reply-To"] = reply_to

    raw_bytes = msg.as_bytes()
    return base64.urlsafe_b64encode(raw_bytes).decode("ascii").rstrip("=")
