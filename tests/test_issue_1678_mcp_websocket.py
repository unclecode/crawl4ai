"""Regression tests for #1678: SDK session messages vs. WebSocket JSON-RPC."""

from pathlib import Path

import pytest

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}


@pytest.fixture
def mcp_app(monkeypatch):
    docker_dir = Path(__file__).resolve().parents[1] / "deploy" / "docker"
    monkeypatch.syspath_prepend(str(docker_dir))
    bridge = pytest.importorskip("mcp_bridge")
    from fastapi import FastAPI

    app = FastAPI(title="WebSocket test")

    @app.get("/example")
    @bridge.mcp_tool("example")
    async def example():
        return "ok"

    bridge.attach_mcp(app, base_url="http://localhost")
    return app


def test_mcp_websocket_initialize_and_list_tools(mcp_app):
    from fastapi.testclient import TestClient

    with TestClient(mcp_app) as client, client.websocket_connect("/mcp/ws") as ws:
        ws.send_json(INITIALIZE)
        reply = ws.receive_json()
        assert reply["jsonrpc"] == "2.0"
        assert reply["id"] == 1
        assert reply["result"]["serverInfo"]["name"] == mcp_app.title

        ws.send_json({"jsonrpc": "2.0", "method": "notifications/initialized"})
        ws.send_json({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        reply = ws.receive_json()
        assert reply["id"] == 2
        assert [tool["name"] for tool in reply["result"]["tools"]] == ["example"]


def test_disconnect_before_initialize_reply(mcp_app, monkeypatch):
    from fastapi import WebSocket, WebSocketDisconnect
    from fastapi.testclient import TestClient

    original_send = WebSocket.send
    sent = []

    async def peer_gone(self, message):
        if message["type"] == "websocket.send":
            sent.append(message)
            raise WebSocketDisconnect(code=1006)
        await original_send(self, message)

    monkeypatch.setattr(WebSocket, "send", peer_gone)
    with TestClient(mcp_app) as client, client.websocket_connect("/mcp/ws") as ws:
        ws.send_json(INITIALIZE)
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    assert len(sent) == 1
