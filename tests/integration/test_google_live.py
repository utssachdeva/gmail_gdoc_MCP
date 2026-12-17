"""Live Google tests — skipped unless RUN_GOOGLE_IT=1 and credentials exist."""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_GOOGLE_IT") != "1",
    reason="Set RUN_GOOGLE_IT=1 with Google credentials to run live tests",
)


def test_placeholder_live_suite_enabled() -> None:
    # Real cases: send to sandbox inbox + append to test doc.
    # Wired when CI secrets are available.
    assert os.getenv("GOOGLE_CLIENT_ID") or os.getenv("GOOGLE_CLIENT_SECRETS_FILE")
