from mcp_productivity.sanitize import sanitize_html


def test_strips_script() -> None:
    html = "<p>Hi</p><script>alert(1)</script>"
    out = sanitize_html(html)
    assert "<script>" not in out.lower()
    assert "alert" not in out
    assert "Hi" in out



def test_strips_event_handlers() -> None:
    html = '<img src=x onerror="alert(1)"><p onclick="evil()">x</p>'
    out = sanitize_html(html)
    assert "onerror" not in out.lower()
    assert "onclick" not in out.lower()


def test_strips_javascript_href() -> None:
    html = '<a href="javascript:alert(1)">click</a>'
    out = sanitize_html(html)
    assert "javascript:" not in out.lower()


def test_keeps_safe_tags() -> None:
    html = '<p><strong>Bold</strong> and <a href="https://example.com">link</a></p>'
    out = sanitize_html(html)
    assert "<strong>" in out
    assert 'href="https://example.com"' in out
