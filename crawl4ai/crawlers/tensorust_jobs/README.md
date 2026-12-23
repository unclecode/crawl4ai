# Public job monitoring with CrawlerHub

Use `tensorust_jobs` to sample up to ten public LinkedIn listings per search. The crawler sends your chosen keywords and location to the [Tensorust public feed](https://tools.tensorust.com/research-api/openapi.json). No key, browser session or paid plan is needed. Seen IDs stay local.

## Repeated runs

Run this example from an existing scheduler every 30 minutes, using a persistent working directory. Each successful run saves new postings to SQLite. Repeated or overlapping samples are deduplicated by search and posting ID. The first successful run stores the initial sample.

```python
import asyncio
import json
import sqlite3

from crawl4ai import CrawlerHub


async def collect(query, location):
    crawler = CrawlerHub.get("tensorust_jobs")()
    with sqlite3.connect("jobs.db") as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS jobs (query TEXT, location TEXT, id TEXT, "
            "payload TEXT, PRIMARY KEY (query, location, id))"
        )
        seen = {row[0] for row in db.execute(
            "SELECT id FROM jobs WHERE query=? AND location=?", (query, location)
        )}
        result = json.loads(await crawler.run(
            query=query, location=location, seen_ids=seen
        ))
        if "error" in result:
            raise RuntimeError(result["error"])
        db.executemany(
            "INSERT OR IGNORE INTO jobs VALUES (?, ?, ?, ?)",
            [(query, location, item["id"], json.dumps(item)) for item in result["items"]],
        )
        status = result["sample_status"]
        print(status["observed_at"], status["item_count"], result["new_count"])


if __name__ == "__main__":
    asyncio.run(collect("software engineer", "United States"))
```

The source caches samples for 15 minutes and may serve an older observation during an upstream outage. Allow at least 15 minutes between runs and respect any `retry_after` on errors. Do not treat a listing missing from the sample as closed. Published dates and salary text can be absent.

`new_count` counts locally unseen postings. `sample_status.item_count` counts all sampled postings before filtering. Check `sample_status.cap_reached` and warnings for coverage limits. The review URL and optional paid comparison link can contain the search terms. The crawler does not open these links.
