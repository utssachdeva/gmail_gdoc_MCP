"""HTML sanitisation for email bodies."""

from __future__ import annotations

import re

import bleach

_ALLOWED_TAGS = [
    "p",
    "br",
    "b",
    "strong",
    "i",
    "em",
    "u",
    "a",
    "ul",
    "ol",
    "li",
    "span",
    "div",
    "h1",
    "h2",
    "h3",
    "h4",
    "blockquote",
    "pre",
    "code",
]
_ALLOWED_ATTRS = {
    "a": ["href", "title"],
}
_ALLOWED_PROTOCOLS = ["http", "https", "mailto"]

# Remove tags whose *content* must not survive (bleach strip keeps text nodes).
_STRIP_CONTENT_RE = re.compile(
    r"(?is)<(script|style|iframe|object|embed)\b[^>]*>.*?</\1\s*>|<(script|style|iframe|object|embed)\b[^>]*/?>"
)


def sanitize_html(html: str) -> str:
    without_dangerous = _STRIP_CONTENT_RE.sub("", html)
    return bleach.clean(
        without_dangerous,
        tags=_ALLOWED_TAGS,
        attributes=_ALLOWED_ATTRS,
        protocols=_ALLOWED_PROTOCOLS,
        strip=True,
    )

