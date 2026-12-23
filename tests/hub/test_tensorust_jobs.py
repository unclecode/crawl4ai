"""Offline CrawlerHub tests with synthetic public listings."""

import asyncio
import json
from unittest.mock import patch

import httpx
import pytest

from crawl4ai import CrawlerHub


def run(**kwargs):
    crawler = CrawlerHub.get("tensorust_jobs")()
    return json.loads(asyncio.run(crawler.run(**kwargs)))


def snapshot():
    observed = "2026-01-01T12:00:00Z"
    return {
        "items": [
            {
                "id": f"linkedin:{number}",
                "sample_id": "sample",
                "observed_at": observed,
                "salary": None,
            }
            for number in (1, 2)
        ],
        "sample_status": {
            "product": "linkedin-jobs",
            "id": "sample",
            "observed_at": observed,
            "item_count": 2,
            "cap_reached": False,
        },
    }


def test_local_dedup_preserves_coverage():
    sample = snapshot()
    with patch.object(
        httpx.AsyncClient, "get", return_value=httpx.Response(200, json=sample)
    ) as get:
        result = run(query="C++ & data", location="Boston", seen_ids={"linkedin:1"})
        get.assert_awaited_once_with(
            "https://tools.tensorust.com/research-feeds/linkedin-jobs",
            params={
                "format": "json",
                "channel": "crawl4ai",
                "keywords": "C++ & data",
                "location": "Boston",
            },
        )
        assert result["items"] == sample["items"][1:]
        assert result["new_count"] == 1
        assert result["sample_status"] == sample["sample_status"]
        repeated = run(
            query="C++ & data", location="Boston", seen_ids=["linkedin:1", "linkedin:2"]
        )
        assert repeated["items"] == []
        assert repeated["sample_status"]["item_count"] == 2


@pytest.mark.parametrize(
    "options",
    [
        {"query": " "},
        {"location": "x" * 101},
        {"url": "https://example.org/"},
        {"seen_ids": "linkedin:1"},
    ],
)
def test_invalid_inputs_stay_local(options):
    with patch.object(httpx.AsyncClient, "get") as get:
        assert "error" in run(**{"query": "engineer", "location": "Boston", **options})
        get.assert_not_awaited()


@pytest.mark.parametrize("status", [302, 429, 503])
def test_failed_sample_is_not_an_empty_result(status):
    response = httpx.Response(status, headers={"Retry-After": "900"})
    with patch.object(httpx.AsyncClient, "get", return_value=response) as get:
        result = run(query="engineer", location="Boston")
        get.assert_awaited_once()
        assert str(status) in result["error"]
        assert result["retry_after"] == "900"
        assert "items" not in result


def test_mixed_snapshot_rejected():
    sample = snapshot()
    sample["items"][0]["sample_id"] = "different"
    with patch.object(
        httpx.AsyncClient, "get", return_value=httpx.Response(200, json=sample)
    ):
        assert "error" in run(query="engineer", location="Boston")
