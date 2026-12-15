# WARC Export

`WARCWriter` writes crawl results to a [WARC](https://iipc.github.io/warc-specifications/specifications/warc-format/warc-1.1/) file (ISO 28500), the format that web archives use. Replay and processing tools such as pywb, ReplayWeb.page and warcio read it, so you can keep a crawl, share it, or check later what a page said on the day you crawled it.

The writer uses only the standard library. Nothing changes for crawls that don't use it.

## Quick start

```python
import asyncio
from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, WARCWriter

async def main():
    config = CrawlerRunConfig(stream=True)
    urls = ["https://example.com", "https://example.org"]

    async with AsyncWebCrawler() as crawler:
        with WARCWriter("crawl.warc.gz") as warc:
            async for result in await crawler.arun_many(urls, config=config):
                warc.write_result(result)

asyncio.run(main())
```

`write_result()` also takes the container that `arun()` returns, and `write_results()` takes any iterable of results.

## What gets written

The file starts with a `warcinfo` record that names the crawl4ai version. Then, for each successful result:

| Record | Target URI | Content |
|--------|------------|---------|
| `resource` | final URL (`redirected_url`, or `url`) | The page HTML, as UTF-8 |
| `metadata` | final URL | JSON: requested URL, redirect target, status codes, original response headers, cache status |
| `conversion` | final URL | The raw markdown (`text/markdown`) |
| `resource` | `urn:screenshot:<final URL>` | The screenshot (PNG or JPEG), if `screenshot=True` |
| `resource` | `urn:pdf:<final URL>` | The PDF, if `pdf=True` |
| `resource` | `urn:mhtml:<final URL>` | The MHTML snapshot, if `capture_mhtml=True` |

The extra records point back to the page record with `WARC-Concurrent-To`, or `WARC-Refers-To` for the markdown. Each record has a `WARC-Block-Digest` (base32 SHA-1). Failed results, and results without HTML, are skipped.

!!! note "Why `resource` and not `response`?"
    A WARC `response` record holds the exact HTTP response the server sent. In browser mode, `result.html` is the DOM after JavaScript ran, and even the HTTP strategy gives decoded text, not the original bytes. So the page is stored as a `resource` record, and the original status and headers go in the `metadata` record.

For results served from the cache, `WARC-Date` is the time the page was first fetched (`cached_at`), not the time the file was written.

## Options

```python
WARCWriter(
    "crawl.warc.gz",           # path, or a binary file object
    gzip=None,                 # default: on for paths ending in .gz
    warcinfo={"operator": "Docs team", "description": "Weekly docs crawl"},
    include_metadata=True,
    include_markdown=True,
    include_media=True,        # screenshot, PDF, MHTML
)
```

- A path is opened in append mode, so several runs can add to one file. Each run adds its own `warcinfo` record.
- With `gzip` on, each record is its own gzip member, which is the usual `.warc.gz` layout and lets tools seek to a single record.
- A file object you pass in is not closed by the writer.
- Writes are thread-safe. They are synchronous; for very large pages in an async program you can call `await asyncio.to_thread(warc.write_result, result)`.

## Checking the file

With [warcio](https://github.com/webrecorder/warcio) installed:

```bash
warcio check -v crawl.warc.gz   # verify every digest
warcio index crawl.warc.gz      # list the records
```
