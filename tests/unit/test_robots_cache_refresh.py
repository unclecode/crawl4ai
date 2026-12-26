"""An expired robots.txt entry must become fresh again after it is refetched.

RobotsParser only wrote the cache row when the content had changed, so a
robots.txt that stayed the same kept its old fetch_time: once the TTL passed,
every single check downloaded it again.
"""

import sqlite3

import pytest
import pytest_asyncio
from aiohttp import web

from crawl4ai.utils import RobotsParser

OLD_RULES = "User-agent: *\nDisallow: /private/\n"
NEW_RULES = "User-agent: *\nDisallow: /other/\n"


@pytest_asyncio.fixture
async def robots_server():
    """Serves state["rules"] as robots.txt and counts the requests for it."""
    state = {"rules": OLD_RULES, "requests": 0}

    async def robots_txt(request):
        state["requests"] += 1
        return web.Response(text=state["rules"])

    app = web.Application()
    app.router.add_get("/robots.txt", robots_txt)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    state["url"] = f"http://127.0.0.1:{runner.addresses[0][1]}"
    yield state
    await runner.cleanup()


def expire(parser):
    with sqlite3.connect(parser.db_path) as conn:
        conn.execute(
            "UPDATE robots_cache SET fetch_time = fetch_time - ?",
            (parser.cache_ttl + 1,),
        )


@pytest.mark.asyncio
@pytest.mark.parametrize("rules_after_expiry", [OLD_RULES, NEW_RULES])
async def test_expired_entry_is_refetched_once(
    tmp_path, robots_server, rules_after_expiry
):
    parser = RobotsParser(cache_dir=str(tmp_path))
    private = f"{robots_server['url']}/private/page"

    assert not await parser.can_fetch(private)
    expire(parser)
    robots_server["rules"] = rules_after_expiry

    for _ in range(3):
        allowed = await parser.can_fetch(private)
        assert allowed == (rules_after_expiry == NEW_RULES)

    # One request to fill the cache, one after it expired
    assert robots_server["requests"] == 2


@pytest.mark.asyncio
async def test_clear_expired_keeps_a_refetched_entry(tmp_path, robots_server):
    parser = RobotsParser(cache_dir=str(tmp_path))
    page = f"{robots_server['url']}/page"

    await parser.can_fetch(page)
    expire(parser)
    await parser.can_fetch(page)
    parser.clear_expired()
    await parser.can_fetch(page)

    assert robots_server["requests"] == 2
