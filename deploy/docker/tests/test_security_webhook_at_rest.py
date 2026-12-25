"""The webhook_config of a background job must not be written to Redis.

/crawl/job and /llm/job stored it in the job record. Its headers, and sometimes
its URL, carry a secret of the caller's own service. Nothing read the field back,
and the record outlives the job (one hour by default), so the secret stayed in
Redis and in its dump file.

Real app behind TestClient, with an in-memory Redis. No browser or network.
"""

import asyncio
import json

import pytest

pytestmark = pytest.mark.posture

HOOK_URL = "https://hooks.example.com/services/url-token-0123456789"
SECRET = "header-secret-0123456789"


class _FakeRedis:
    """In-memory hashes. `written` keeps every value that ever reached Redis."""

    def __init__(self):
        self.hashes = {}
        self.written = []

    async def hset(self, key, mapping):
        self.written.append(mapping)
        encoded = {k.encode(): v.encode() for k, v in mapping.items()}
        self.hashes.setdefault(key, {}).update(encoded)

    async def expire(self, key, ttl):
        pass

    async def hgetall(self, key):
        return self.hashes.get(key, {})


@pytest.mark.parametrize(
    "path, body, final_status",
    [
        ("/crawl/job", {"urls": ["https://example.com"]}, "completed"),
        # This provider is refused before a browser starts, so the job fails.
        (
            "/llm/job",
            {"url": "https://example.com", "q": "title", "provider": "nosuch/model"},
            "failed",
        ),
    ],
)
def test_webhook_config_is_delivered_but_not_stored(
    stock_client, offline_dns, monkeypatch, path, body, final_status
):
    import api
    import job
    from auth import create_access_token
    from webhook import WebhookDeliveryService

    redis, queued, delivered = _FakeRedis(), [], []

    def enqueue(background_tasks, factory, principal=None):
        queued.append(factory)

    async def crawl(**kwargs):
        return {"success": True, "results": []}

    async def deliver(self, url, payload, headers):
        delivered.append((url, payload["status"], headers.get("X-Webhook-Secret")))
        return 200

    monkeypatch.setattr(job, "_redis", redis)
    monkeypatch.setattr(api, "_enqueue_job", enqueue)
    monkeypatch.setattr(api, "handle_crawl_request", crawl)
    monkeypatch.setattr(WebhookDeliveryService, "_deliver", deliver)

    auth = {"Authorization": f"Bearer {create_access_token({'sub': 'u@x.com'})}"}
    webhook_config = {
        "webhook_url": HOOK_URL,
        "webhook_headers": {"X-Webhook-Secret": SECRET},
    }
    r = stock_client.post(
        path, json={**body, "webhook_config": webhook_config}, headers=auth
    )
    assert r.is_success, r.text
    asyncio.run(queued.pop()())

    assert delivered == [(HOOK_URL, final_status, SECRET)]
    status = stock_client.get(f"{path}/{r.json()['task_id']}", headers=auth)
    assert status.json()["status"] == final_status

    stored = json.dumps(redis.written)
    assert SECRET not in stored
    assert HOOK_URL not in stored
