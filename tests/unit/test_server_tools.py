import pytest

from mcp_productivity.config import Settings
from mcp_productivity.server import create_server


@pytest.mark.asyncio
async def test_lists_exactly_two_tools() -> None:
    server = create_server(Settings())
    tools = await server.list_tools()
    names = sorted(t.name for t in tools)
    assert names == ["append_to_google_doc", "send_email"]
    for tool in tools:
        assert tool.description
        schema = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None)
        assert schema
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is False
        assert tool.annotations.open_world_hint is True

