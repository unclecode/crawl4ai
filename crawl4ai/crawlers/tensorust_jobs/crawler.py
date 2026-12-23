"""Collect a bounded public LinkedIn job sample via Tensorust."""

import json
from collections.abc import Collection

import httpx

from crawl4ai.hub import BaseCrawler

_ENDPOINT = "https://tools.tensorust.com/research-feeds/linkedin-jobs"

__meta__ = {
    "version": "1.0.0",
    "tested_on": [_ENDPOINT],
    "rate_limit": "Allow at least 15 minutes between refreshes of a search",
    "description": "Public LinkedIn job samples by keyword and location via Tensorust",
}


class TensorustJobsCrawler(BaseCrawler):
    """Collect public job listings, optionally suppressing previously seen IDs."""

    async def run(
        self,
        url: str = "",
        *,
        query: str = "",
        location: str = "",
        seen_ids: Collection[str] = (),
        **kwargs,
    ) -> str:
        """Return JSON with unseen items and coverage of the original sample.

        Only the public query and location are sent to the fixed Tensorust feed.
        Keep seen_ids locally between successful runs of the same search.
        """
        if url:
            return json.dumps({"error": "Use query and location instead of a URL."})
        for field in (query, location):
            if (
                not isinstance(field, str)
                or not field.strip()
                or len(field) > 100
                or any(ord(char) < 32 for char in field)
            ):
                return json.dumps(
                    {"error": "Provide query and location as 1-100 characters each."}
                )
        if not isinstance(seen_ids, (list, tuple, set, frozenset)) or not all(
            isinstance(value, str) for value in seen_ids
        ):
            return json.dumps({"error": "Provide a collection of posting ID strings."})

        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=False) as client:
                response = await client.get(
                    _ENDPOINT,
                    params={
                        "keywords": query.strip(),
                        "location": location.strip(),
                        "format": "json",
                        "channel": "crawl4ai",
                    },
                )
        except httpx.RequestError:
            return json.dumps({"error": "Could not reach the public job feed."})

        if response.status_code != 200:
            return json.dumps(
                {
                    "error": f"Job feed returned HTTP {response.status_code}.",
                    "retry_after": response.headers.get("Retry-After"),
                }
            )

        try:
            data = response.json()
            status, items = data["sample_status"], data["items"]
            if (
                not isinstance(items, list)
                or len(items) > 10
                or not isinstance(status, dict)
                or status["product"] != "linkedin-jobs"
                or not isinstance(status["id"], str)
                or not status["id"]
                or not isinstance(status["observed_at"], str)
                or not status["observed_at"]
                or type(status["item_count"]) is not int
                or status["item_count"] != len(items)
                or not isinstance(status["cap_reached"], bool)
                or any(
                    not isinstance(row, dict)
                    or not isinstance(row["id"], str)
                    or not row["id"]
                    or row["sample_id"] != status["id"]
                    or row["observed_at"] != status["observed_at"]
                    for row in items
                )
                or len({row["id"] for row in items}) != len(items)
            ):
                raise ValueError
        except (KeyError, ValueError, TypeError):
            return json.dumps({"error": "Invalid public job snapshot."})

        seen = set(seen_ids)
        new_items = [row for row in items if row["id"] not in seen]
        return json.dumps(
            {"items": new_items, "new_count": len(new_items), "sample_status": status}
        )
