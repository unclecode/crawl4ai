import asyncio

import httpx
from fastapi import Depends, FastAPI, Header, Query
from pydantic import BaseModel

from mcp_bridge import attach_mcp, mcp_tool


class MarkdownBody(BaseModel):
    url: str




def _fake_auth(token: str = Header(default="internal-token")) -> dict:
    return {"sub": token}


AUTH_DEP = Depends(_fake_auth)


def _tools_by_name(app: FastAPI) -> dict:
    async def fetch():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/mcp/schema")
            resp.raise_for_status()
            return resp.json()

    data = asyncio.run(fetch())
    return {t["name"]: t["inputSchema"] for t in data["tools"]}


def test_get_tool_lists_query_params_and_excludes_headers():
    app = FastAPI()

    @app.get("/ask")
    @mcp_tool("ask")
    async def ask(
        _td: dict = AUTH_DEP,
        context_type: str = Query("all", pattern="^(code|doc|all)$"),
        query: str = Query(..., description="search query"),
        max_results: int | None = Query(None, ge=1),
    ):
        return {}

    attach_mcp(app, base_url="http://127.0.0.1:8020")
    schema = _tools_by_name(app)["ask"]

    assert schema["type"] == "object"
    assert set(schema["properties"]) == {"context_type", "query", "max_results"}
    assert schema["required"] == ["query"]
    assert schema["properties"]["context_type"]["pattern"] == "^(code|doc|all)$"
    assert schema["properties"]["query"]["description"] == "search query"


def test_get_tool_with_only_optional_params_omits_required():
    app = FastAPI()

    @app.get("/ask")
    @mcp_tool("ask")
    async def ask(query: str | None = Query(None)):
        return {}

    attach_mcp(app, base_url="http://127.0.0.1:8020")
    schema = _tools_by_name(app)["ask"]

    assert set(schema["properties"]) == {"query"}
    assert "required" not in schema


def test_get_tool_without_params_still_has_properties_key():
    app = FastAPI()

    @app.get("/ping")
    @mcp_tool("ping")
    async def ping(_td: dict = AUTH_DEP):
        return {}

    attach_mcp(app, base_url="http://127.0.0.1:8020")
    schema = _tools_by_name(app)["ping"]

    assert schema == {"type": "object", "properties": {}}


def test_post_tool_keeps_pydantic_body_schema():
    app = FastAPI()

    @app.post("/md")
    @mcp_tool("md")
    async def md(body: MarkdownBody, _td: dict = AUTH_DEP):
        return {}

    attach_mcp(app, base_url="http://127.0.0.1:8020")
    schema = _tools_by_name(app)["md"]

    assert schema == MarkdownBody.model_json_schema()


def test_query_tool_proxy_forwards_args_as_query_string(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    import mcp_bridge
    from starlette.routing import Route

    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen["path"] = self.path
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"context snippet")

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(mcp_bridge, "_service_auth_headers", dict)

    async def ask(query: str | None = None):
        return {}

    try:
        route = Route("/ask", endpoint=ask, methods=["GET"])
        port = server.server_address[1]
        proxy = mcp_bridge._make_http_proxy(f"http://127.0.0.1:{port}", route)
        result = asyncio.run(proxy(query="caching tokens"))
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

    assert result == "context snippet"
    assert seen["path"] == "/ask?query=caching+tokens"
