import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from mcp_productivity.server import BearerAuthMiddleware, run_http
from mcp_productivity.config import Settings


async def _ok(_request):
    return PlainTextResponse("ok")


def test_bearer_middleware() -> None:
    app = Starlette(routes=[Route("/mcp", _ok), Route("/health", _ok)])
    app.add_middleware(BearerAuthMiddleware, api_key="secret")
    client = TestClient(app)

    assert client.get("/health").status_code == 200
    assert client.get("/mcp").status_code == 401
    assert client.get("/mcp", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/mcp", headers={"Authorization": "Bearer secret"}).status_code == 200


def test_http_requires_api_key() -> None:
    with pytest.raises(SystemExit):
        run_http(Settings(mcp_api_key=None))
