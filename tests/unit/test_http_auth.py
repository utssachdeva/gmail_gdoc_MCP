import base64

import pytest
from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from mcp_productivity.config import Settings
from mcp_productivity.server import BearerAuthMiddleware, create_http_app, run_http
from mcp_productivity.token_store import bootstrap_token_file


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


def test_create_http_app_requires_api_key() -> None:
    with pytest.raises(RuntimeError):
        create_http_app(Settings(mcp_api_key=None))


def _mcp_post(client: TestClient, payload: dict, token: str | None = "secret"):
    headers = {"Accept": "application/json, text/event-stream"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return client.post("/mcp", json=payload, headers=headers)


def test_stateless_http_app_serves_tools_across_requests() -> None:
    client = TestClient(create_http_app(Settings(mcp_api_key="secret")))

    assert client.get("/health").json() == {"status": "ok"}
    unauthed = _mcp_post(client, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, None)
    assert unauthed.status_code == 401

    for request_id in (1, 2):
        resp = _mcp_post(client, {"jsonrpc": "2.0", "id": request_id, "method": "tools/list"})
        assert resp.status_code == 200
        names = sorted(t["name"] for t in resp.json()["result"]["tools"])
        assert names == ["append_to_google_doc", "send_email"]


def test_bootstrap_token_file_writes_blob(tmp_path) -> None:
    target = tmp_path / "token.json"
    blob = base64.b64encode(b"encrypted-bytes").decode()
    cfg = Settings(token_blob_b64=blob, google_token_path=str(target))

    assert bootstrap_token_file(cfg) == target
    assert target.read_bytes() == b"encrypted-bytes"

    target.write_bytes(b"existing")
    bootstrap_token_file(cfg)
    assert target.read_bytes() == b"existing"

    cfg.force_token_bootstrap = True
    bootstrap_token_file(cfg)
    assert target.read_bytes() == b"encrypted-bytes"


def test_bootstrap_token_file_defaults_to_temp_dir(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    cfg = Settings(token_blob_b64=base64.b64encode(b"x").decode(), google_token_path=None)

    path = bootstrap_token_file(cfg)
    assert path == tmp_path / "token.json"
    assert cfg.google_token_path == str(tmp_path / "token.json")


def test_bootstrap_token_file_noop_without_blob() -> None:
    assert bootstrap_token_file(Settings(token_blob_b64=None)) is None
