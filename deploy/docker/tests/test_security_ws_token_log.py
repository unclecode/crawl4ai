"""The ?token= credential of a WebSocket must not end up in the server log.

A browser cannot set headers on a WebSocket, so the dashboard connects to
/monitor/ws?token=<API token>. uvicorn logs that URL at INFO for every
WebSocket it accepts or refuses, so the operator's admin token was readable in
`docker logs`.

The app runs under a real uvicorn on loopback, because TestClient logs nothing.
No browser or Redis.
"""

import asyncio
import logging

import pytest
import uvicorn
import websockets

pytestmark = pytest.mark.posture

TOKEN = "operator-token-0123456789"


async def _open_websocket(app, path) -> bool:
    """Connect to `path` and return whether the server accepted the socket."""
    server = uvicorn.Server(
        uvicorn.Config(app, port=0, lifespan="off", log_config=None)
    )
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        async with websockets.connect(f"ws://127.0.0.1:{port}{path}", proxy=None):
            return True
    except websockets.InvalidStatus:
        return False
    finally:
        server.should_exit = server.force_exit = True
        await serving


@pytest.mark.parametrize("sent, accepted", [(TOKEN, True), (TOKEN + "-old", False)])
def test_websocket_token_is_not_logged(
    server_module, monkeypatch, caplog, sent, accepted
):
    import monitor

    monkeypatch.setenv("CRAWL4AI_API_TOKEN", TOKEN)
    monkeypatch.setattr(monitor, "monitor_stats", monitor.MonitorStats(redis=None))
    caplog.set_level(logging.INFO, logger="uvicorn.error")

    path = f"/monitor/ws?token={sent}&tab=1"
    assert asyncio.run(_open_websocket(server_module.app, path)) is accepted

    lines = [r.getMessage() for r in caplog.records if "/monitor/ws" in r.getMessage()]
    assert len(lines) == 1
    assert TOKEN not in lines[0]
    assert "&tab=1" in lines[0]


def test_access_log_line_is_masked_and_still_formats(server_module, caplog):
    """uvicorn's AccessFormatter unpacks record.args, so they must keep their shape."""
    from uvicorn.logging import AccessFormatter

    caplog.set_level(logging.INFO, logger="uvicorn.access")
    logging.getLogger("uvicorn.access").info(
        '%s - "%s %s HTTP/%s" %d',
        "127.0.0.1:5000",
        "GET",
        f"/metrics?token={TOKEN}",
        "1.1",
        401,
    )
    line = AccessFormatter(use_colors=False).format(caplog.records[-1])
    assert line.startswith('127.0.0.1:5000 - "GET /metrics?token=')
    assert TOKEN not in line
