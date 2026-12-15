"""WARCWriter turns crawl results into WARC/1.1 records (#2717).

Most tests build ``CrawlResult`` objects by hand and parse the file back with a
small reader, so they run without a browser or the network. When ``warcio`` is
installed, the output is also read and digest-checked with it.
"""

import asyncio
import base64
import gzip
import hashlib
import io
import json
import threading

import pytest

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig, WARCWriter
from crawl4ai.models import CrawlResult, CrawlResultContainer, MarkdownGenerationResult

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16


def make_result(url="https://example.com/start", **overrides):
    data = dict(
        url=url,
        html="<html><body><h1>Héllo</h1></body></html>",
        success=True,
        status_code=200,
        redirected_url="https://example.com/final",
        response_headers={
            "content-type": "text/html; charset=ISO-8859-1",
            "server": "test",
        },
        markdown=MarkdownGenerationResult(
            raw_markdown="# Héllo",
            markdown_with_citations="# Héllo",
            references_markdown="",
        ),
    )
    data.update(overrides)
    return CrawlResult(**data)


def parse_warc(data):
    """Split an uncompressed WARC byte string into (headers, block) pairs."""
    records = []
    stream = io.BytesIO(data)
    while True:
        version = stream.readline()
        if not version:
            break
        assert version == b"WARC/1.1\r\n"
        headers = {}
        while True:
            line = stream.readline()
            assert line.endswith(b"\r\n")
            if line == b"\r\n":
                break
            name, _, value = line.decode("utf-8").partition(": ")
            headers[name] = value.rstrip("\r\n")
        block = stream.read(int(headers["Content-Length"]))
        assert stream.read(4) == b"\r\n\r\n"
        records.append((headers, block))
    return records


def sha1_b32(data):
    return "sha1:" + base64.b32encode(hashlib.sha1(data).digest()).decode()


def write(results, **kwargs):
    buffer = io.BytesIO()
    with WARCWriter(buffer, **kwargs) as writer:
        for result in results:
            writer.write_result(result)
    return buffer.getvalue()


def test_page_metadata_and_markdown_records():
    records = parse_warc(write([make_result()]))
    types = [headers["WARC-Type"] for headers, _ in records]
    assert types == ["warcinfo", "resource", "metadata", "conversion"]

    (info, info_body), (page, html), (meta, meta_body), (conv, md) = records
    assert info["Content-Type"] == "application/warc-fields"
    assert b"software: crawl4ai/" in info_body
    assert b"format: WARC File Format 1.1" in info_body

    # The page is stored at the final URL, as UTF-8 whatever the server said.
    assert page["WARC-Target-URI"] == "https://example.com/final"
    assert page["Content-Type"] == "text/html; charset=utf-8"
    assert html.decode("utf-8") == "<html><body><h1>Héllo</h1></body></html>"

    assert meta["Content-Type"] == "application/json"
    assert meta["WARC-Concurrent-To"] == page["WARC-Record-ID"]
    metadata = json.loads(meta_body)
    assert metadata["url"] == "https://example.com/start"
    assert metadata["redirected_url"] == "https://example.com/final"
    assert metadata["status_code"] == 200
    assert metadata["response_headers"]["server"] == "test"

    assert conv["Content-Type"] == "text/markdown; charset=utf-8"
    assert conv["WARC-Refers-To"] == page["WARC-Record-ID"]
    assert md.decode("utf-8") == "# Héllo"

    ids = set()
    for headers, block in records:
        assert headers["WARC-Block-Digest"] == sha1_b32(block)
        assert headers["WARC-Record-ID"].startswith("<urn:uuid:")
        ids.add(headers["WARC-Record-ID"])
        if headers["WARC-Type"] != "warcinfo":
            assert headers["WARC-Warcinfo-ID"] == info["WARC-Record-ID"]
            assert headers["WARC-Payload-Digest"] == headers["WARC-Block-Digest"]
    assert len(ids) == len(records)


def test_write_result_returns_record_ids_in_file_order():
    buffer = io.BytesIO()
    with WARCWriter(buffer) as writer:
        ids = writer.write_result(make_result())
    records = parse_warc(buffer.getvalue())
    assert ids == [headers["WARC-Record-ID"] for headers, _ in records[1:]]
    assert writer.warcinfo_id == records[0][0]["WARC-Record-ID"]


def test_failed_and_empty_results_are_skipped():
    failed = make_result(success=False, error_message="boom")
    empty = make_result(html="")
    buffer = io.BytesIO()
    with WARCWriter(buffer) as writer:
        assert writer.write_result(failed) == []
        assert writer.write_result(empty) == []
    assert [h["WARC-Type"] for h, _ in parse_warc(buffer.getvalue())] == ["warcinfo"]


def test_container_writes_every_result():
    container = CrawlResultContainer(
        [
            make_result(redirected_url="https://example.com/a"),
            make_result(redirected_url="https://example.com/b"),
        ]
    )
    records = parse_warc(
        write([container], include_metadata=False, include_markdown=False)
    )
    assert [h["WARC-Target-URI"] for h, _ in records[1:]] == [
        "https://example.com/a",
        "https://example.com/b",
    ]


def test_media_records():
    result = make_result(
        screenshot=base64.b64encode(JPEG).decode(),
        pdf=b"%PDF-1.7 test",
        mhtml="MIME-Version: 1.0\r\n\r\nbody",
    )
    records = parse_warc(
        write([result], include_metadata=False, include_markdown=False)
    )
    page_id = records[1][0]["WARC-Record-ID"]
    media = {h["WARC-Target-URI"]: (h, block) for h, block in records[2:]}

    shot_headers, shot = media["urn:screenshot:https://example.com/final"]
    assert shot_headers["Content-Type"] == "image/jpeg"
    assert shot == JPEG
    pdf_headers, pdf = media["urn:pdf:https://example.com/final"]
    assert pdf_headers["Content-Type"] == "application/pdf"
    assert pdf == b"%PDF-1.7 test"
    mhtml_headers, _ = media["urn:mhtml:https://example.com/final"]
    assert mhtml_headers["Content-Type"] == "multipart/related"
    for headers, _ in media.values():
        assert headers["WARC-Type"] == "resource"
        assert headers["WARC-Concurrent-To"] == page_id


def test_png_screenshot_type():
    result = make_result(screenshot=base64.b64encode(PNG).decode())
    records = parse_warc(
        write([result], include_metadata=False, include_markdown=False)
    )
    assert records[-1][0]["Content-Type"] == "image/png"


def test_optional_records_can_be_turned_off():
    result = make_result(screenshot=base64.b64encode(PNG).decode(), pdf=b"%PDF")
    records = parse_warc(
        write(
            [result],
            include_metadata=False,
            include_markdown=False,
            include_media=False,
        )
    )
    assert [h["WARC-Type"] for h, _ in records] == ["warcinfo", "resource"]


def test_falls_back_to_requested_url_and_html_type():
    result = make_result(redirected_url=None, response_headers=None, markdown=None)
    records = parse_warc(write([result]))
    page = records[1][0]
    assert page["WARC-Target-URI"] == "https://example.com/start"
    assert page["Content-Type"] == "text/html; charset=utf-8"
    assert "conversion" not in [h["WARC-Type"] for h, _ in records]


def test_non_html_text_keeps_its_mime_type():
    result = make_result(
        html='{"a": 1}', response_headers={"Content-Type": "application/json"}
    )
    page = parse_warc(write([result]))[1][0]
    assert page["Content-Type"] == "application/json; charset=utf-8"


def test_header_values_cannot_inject_lines():
    result = make_result(
        redirected_url="https://example.com/a b\r\nWARC-Type: response",
        response_headers={"content-type": "text/html\r\nX-Evil: 1"},
    )
    records = parse_warc(write([result], warcinfo={"operator": "me\r\nX-Evil: 1"}))
    for headers, _ in records:
        assert "X-Evil" not in headers
    page = records[1][0]
    assert page["WARC-Type"] == "resource"
    assert (
        page["WARC-Target-URI"] == "https://example.com/a%20b%20WARC-Type:%20response"
    )
    assert b"operator: me X-Evil: 1\r\n" in records[0][1]


def test_cached_results_keep_their_fetch_date():
    result = make_result(cached_at=0.0)
    records = parse_warc(write([result]))
    assert records[1][0]["WARC-Date"] == "1970-01-01T00:00:00Z"
    assert records[0][0]["WARC-Date"] != "1970-01-01T00:00:00Z"


def test_gz_path_writes_one_gzip_member_per_record(tmp_path):
    path = tmp_path / "crawl.warc.gz"
    with WARCWriter(path) as writer:
        writer.write_result(make_result())
    raw = path.read_bytes()
    assert raw[:2] == b"\x1f\x8b"
    assert raw.count(b"\x1f\x8b\x08") == 4  # warcinfo + 3 records

    records = parse_warc(gzip.decompress(raw))
    assert records[0][0]["WARC-Filename"] == "crawl.warc.gz"
    assert len(records) == 4


def test_plain_path_is_uncompressed_and_appends(tmp_path):
    path = tmp_path / "crawl.warc"
    for _ in range(2):
        with WARCWriter(path) as writer:
            writer.write_result(make_result())
    records = parse_warc(path.read_bytes())
    assert [h["WARC-Type"] for h, _ in records].count("warcinfo") == 2
    assert len(records) == 8


def test_gzip_can_be_forced_for_file_objects():
    data = write([make_result()], gzip=True)
    assert len(parse_warc(gzip.decompress(data))) == 4


def test_concurrent_writes_do_not_interleave():
    buffer = io.BytesIO()
    writer = WARCWriter(buffer)
    threads = [
        threading.Thread(
            target=lambda i=i: writer.write_result(
                make_result(redirected_url=f"https://example.com/{i}")
            )
        )
        for i in range(20)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    writer.close()
    records = parse_warc(buffer.getvalue())
    assert len(records) == 1 + 20 * 3
    for headers, block in records:
        assert headers["WARC-Block-Digest"] == sha1_b32(block)


def test_write_after_close_raises():
    writer = WARCWriter(io.BytesIO())
    writer.close()
    writer.close()  # closing twice is fine
    with pytest.raises(ValueError):
        writer.write_result(make_result())


def test_file_objects_are_left_open():
    buffer = io.BytesIO()
    WARCWriter(buffer).close()
    assert not buffer.closed


def test_warcio_reads_and_verifies_the_file(tmp_path):
    archiveiterator = pytest.importorskip("warcio.archiveiterator")
    path = tmp_path / "crawl.warc.gz"
    with WARCWriter(path) as writer:
        writer.write_result(
            make_result(screenshot=base64.b64encode(PNG).decode(), pdf=b"%PDF-1.7")
        )

    with open(path, "rb") as stream:
        seen = []
        for record in archiveiterator.ArchiveIterator(stream, check_digests="raise"):
            seen.append(
                (record.rec_type, record.rec_headers.get_header("WARC-Target-URI"))
            )
            record.content_stream().read()
    assert seen == [
        ("warcinfo", None),
        ("resource", "https://example.com/final"),
        ("metadata", "https://example.com/final"),
        ("conversion", "https://example.com/final"),
        ("resource", "urn:screenshot:https://example.com/final"),
        ("resource", "urn:pdf:https://example.com/final"),
    ]


def test_real_crawl_result_round_trip(tmp_path):
    """A result from a real (raw HTML) crawl writes cleanly."""
    html = "<html><body><h1>Archive me</h1><p>Some text for the page.</p></body></html>"

    async def crawl():
        async with AsyncWebCrawler() as crawler:
            return await crawler.arun(f"raw:{html}", config=CrawlerRunConfig())

    result = asyncio.run(crawl())
    assert result.success

    path = tmp_path / "raw.warc"
    with WARCWriter(path) as writer:
        ids = writer.write_result(result)
    records = parse_warc(path.read_bytes())
    assert len(ids) == len(records) - 1
    page_html = records[1][1].decode("utf-8")
    assert "Archive me" in page_html
    conversion = [block for h, block in records if h["WARC-Type"] == "conversion"]
    assert b"Archive me" in conversion[0]
