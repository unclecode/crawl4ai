"""Write crawl results to WARC files.

WARC (ISO 28500) is the file format that web archives and replay tools read:
pywb, ReplayWeb.page, warcio, and the Common Crawl tooling. ``WARCWriter``
turns ``CrawlResult`` objects into WARC/1.1 records, so a crawl can be kept,
shared or replayed without a custom export format.

For each successful result the writer emits:

* a ``resource`` record with the page HTML, at the final URL. It is a
  ``resource`` record, not a ``response`` record: in browser mode the HTML is
  the rendered DOM, not the bytes the server sent, and a ``response`` record
  would claim otherwise.
* a ``metadata`` record (JSON) with the requested URL, the redirect target, the
  status codes and the original response headers.
* a ``conversion`` record with the raw markdown.
* ``resource`` records for the screenshot, PDF and MHTML, when the crawl
  captured them.

The writer needs only the standard library.
"""

from __future__ import annotations

import base64
import binascii
import gzip as gzip_module
import hashlib
import io
import json
import os
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, BinaryIO, Dict, Iterable, List, Optional, Tuple, Union
from urllib.parse import quote

from .__version__ import __version__

__all__ = ["WARCWriter"]

WARC_VERSION = "WARC/1.1"
_WARC_SPEC_URL = (
    "https://iipc.github.io/warc-specifications/specifications/" "warc-format/warc-1.1/"
)

# Characters a URI may contain unescaped (RFC 3986 reserved + unreserved, plus
# "%" so existing escapes are kept). Anything else, such as spaces, is escaped.
_URI_SAFE = "!#$%&'()*+,/:;=?@[]~"

PathOrFile = Union[str, "os.PathLike[str]", BinaryIO]


def _warc_date(timestamp: Optional[float] = None) -> str:
    """Return a WARC-Date value (UTC, ISO 8601, second precision)."""
    moment = (
        datetime.fromtimestamp(timestamp, tz=timezone.utc)
        if timestamp is not None
        else datetime.now(timezone.utc)
    )
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _digest(data: bytes) -> str:
    """Return a digest in the conventional WARC form: base32 SHA-1."""
    return "sha1:" + base64.b32encode(hashlib.sha1(data).digest()).decode("ascii")


def _record_id() -> str:
    return f"<urn:uuid:{uuid.uuid4()}>"


def _clean_header_value(value: Any) -> str:
    """Stop a header value from breaking out of its line."""
    return " ".join(str(value).splitlines()).strip()


def _clean_uri(uri: str) -> str:
    return quote(_clean_header_value(uri), safe=_URI_SAFE)


def _header(headers: Optional[dict], name: str) -> Optional[str]:
    """Look up an HTTP header without regard to case."""
    if not headers:
        return None
    lowered = name.lower()
    for key, value in headers.items():
        if str(key).lower() == lowered:
            return str(value)
    return None


def _image_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    return "application/octet-stream"


class WARCWriter:
    """Write ``CrawlResult`` objects to a WARC/1.1 file.

    Args:
        target: A file path, or a binary file object opened for writing. A path
            is opened in append mode, so several runs can add to one file.
        gzip: Compress each record as its own gzip member, the usual
            ``.warc.gz`` layout. By default this is on when ``target`` is a
            path that ends in ``.gz`` and off otherwise.
        warcinfo: Extra fields for the ``warcinfo`` record at the start of the
            file, e.g. ``{"operator": "Jane Doe", "description": "Docs crawl"}``.
        include_metadata: Write a ``metadata`` record for each page.
        include_markdown: Write a ``conversion`` record with the page markdown.
        include_media: Write records for the screenshot, PDF and MHTML.

    Example:
        >>> with WARCWriter("crawl.warc.gz") as warc:
        ...     async for result in await crawler.arun_many(urls, config=config):
        ...         warc.write_result(result)

    Writes are synchronous and thread-safe.
    """

    def __init__(
        self,
        target: PathOrFile,
        *,
        gzip: Optional[bool] = None,
        warcinfo: Optional[Dict[str, Any]] = None,
        include_metadata: bool = True,
        include_markdown: bool = True,
        include_media: bool = True,
    ) -> None:
        if isinstance(target, (str, os.PathLike)):
            path = os.fspath(target)
            self._file: BinaryIO = open(path, "ab")
            self._owns_file = True
            self.filename: Optional[str] = os.path.basename(path)
            default_gzip = path.endswith(".gz")
        else:
            self._file = target
            self._owns_file = False
            self.filename = None
            default_gzip = False

        self.gzip = default_gzip if gzip is None else gzip
        self.include_metadata = include_metadata
        self.include_markdown = include_markdown
        self.include_media = include_media
        self._lock = threading.Lock()
        self._closed = False
        self.warcinfo_id = self._write_warcinfo(warcinfo or {})

    # ------------------------------------------------------------------ #
    # Public API
    # ------------------------------------------------------------------ #
    def write_result(self, result: Any) -> List[str]:
        """Write one crawl result and return the IDs of the records written.

        Failed results, and results without HTML, are skipped and give an empty
        list. A ``CrawlResultContainer`` writes each result it holds.
        """
        from .models import CrawlResultContainer

        if isinstance(result, CrawlResultContainer):
            return self.write_results(result)

        if not getattr(result, "success", False) or not getattr(result, "html", None):
            return []

        records = self._build_records(result)
        with self._lock:
            self._check_open()
            for _, data in records:
                self._file.write(data)
            self._file.flush()
        return [record_id for record_id, _ in records]

    def write_results(self, results: Iterable[Any]) -> List[str]:
        """Write several crawl results and return all the record IDs."""
        ids: List[str] = []
        for result in results:
            ids.extend(self.write_result(result))
        return ids

    def close(self) -> None:
        """Flush the file, and close it if the writer opened it."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._file.flush()
            if self._owns_file:
                self._file.close()

    def __enter__(self) -> "WARCWriter":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ #
    # Record building
    # ------------------------------------------------------------------ #
    def _check_open(self) -> None:
        if self._closed:
            raise ValueError("I/O operation on a closed WARCWriter")

    def _write_warcinfo(self, extra: Dict[str, Any]) -> str:
        fields: Dict[str, Any] = {
            "software": f"crawl4ai/{__version__}",
            "format": "WARC File Format 1.1",
            "conformsTo": _WARC_SPEC_URL,
        }
        fields.update(extra)
        body = "".join(
            f"{_clean_header_value(key)}: {_clean_header_value(value)}\r\n"
            for key, value in fields.items()
        ).encode("utf-8")

        record_id = _record_id()
        headers = [
            ("WARC-Type", "warcinfo"),
            ("WARC-Record-ID", record_id),
            ("WARC-Date", _warc_date()),
        ]
        if self.filename:
            headers.append(("WARC-Filename", _clean_header_value(self.filename)))
        headers.append(("Content-Type", "application/warc-fields"))

        data = self._serialize(headers, body, payload=False)
        with self._lock:
            self._file.write(data)
            self._file.flush()
        return record_id

    def _build_records(self, result: Any) -> List[Tuple[str, bytes]]:
        target_uri = _clean_uri(result.redirected_url or result.url)
        date = _warc_date(getattr(result, "cached_at", None))
        records: List[Tuple[str, bytes]] = []

        def add(
            warc_type: str,
            uri: str,
            content_type: str,
            body: bytes,
            extra: Optional[List[Tuple[str, str]]] = None,
        ) -> str:
            record_id = _record_id()
            headers = [
                ("WARC-Type", warc_type),
                ("WARC-Record-ID", record_id),
                ("WARC-Date", date),
                ("WARC-Target-URI", uri),
                ("WARC-Warcinfo-ID", self.warcinfo_id),
            ]
            headers.extend(extra or [])
            headers.append(("Content-Type", content_type))
            records.append((record_id, self._serialize(headers, body)))
            return record_id

        # The page itself.
        mime = _header(result.response_headers, "Content-Type") or "text/html"
        mime = mime.split(";")[0].strip().lower() or "text/html"
        page_id = add(
            "resource",
            target_uri,
            f"{_clean_header_value(mime)}; charset=utf-8",
            result.html.encode("utf-8", errors="replace"),
        )
        linked_to_page = [("WARC-Concurrent-To", page_id)]

        if self.include_metadata:
            metadata = {
                "url": result.url,
                "redirected_url": result.redirected_url,
                "status_code": result.status_code,
                "redirected_status_code": getattr(
                    result, "redirected_status_code", None
                ),
                "response_headers": result.response_headers or {},
                "cache_status": getattr(result, "cache_status", None),
                "session_id": getattr(result, "session_id", None),
            }
            add(
                "metadata",
                target_uri,
                "application/json",
                json.dumps(metadata, ensure_ascii=False, default=str).encode("utf-8"),
                linked_to_page,
            )

        if self.include_markdown:
            markdown = getattr(result, "markdown", None)
            raw_markdown = getattr(markdown, "raw_markdown", None) if markdown else None
            if raw_markdown:
                add(
                    "conversion",
                    target_uri,
                    "text/markdown; charset=utf-8",
                    raw_markdown.encode("utf-8", errors="replace"),
                    [("WARC-Refers-To", page_id)],
                )

        if self.include_media:
            screenshot = self._decode_screenshot(getattr(result, "screenshot", None))
            if screenshot:
                add(
                    "resource",
                    f"urn:screenshot:{target_uri}",
                    _image_type(screenshot),
                    screenshot,
                    linked_to_page,
                )
            pdf = getattr(result, "pdf", None)
            if pdf:
                add(
                    "resource",
                    f"urn:pdf:{target_uri}",
                    "application/pdf",
                    bytes(pdf),
                    linked_to_page,
                )
            mhtml = getattr(result, "mhtml", None)
            if mhtml:
                add(
                    "resource",
                    f"urn:mhtml:{target_uri}",
                    "multipart/related",
                    mhtml.encode("utf-8", errors="replace"),
                    linked_to_page,
                )

        return records

    @staticmethod
    def _decode_screenshot(screenshot: Optional[str]) -> Optional[bytes]:
        if not screenshot:
            return None
        try:
            return base64.b64decode(screenshot, validate=False)
        except (binascii.Error, ValueError):
            return None

    def _serialize(
        self,
        headers: List[Tuple[str, str]],
        body: bytes,
        payload: bool = True,
    ) -> bytes:
        digest = _digest(body)
        all_headers = list(headers)
        all_headers.append(("WARC-Block-Digest", digest))
        if payload:
            # Outside response/request records the payload is the whole block.
            all_headers.append(("WARC-Payload-Digest", digest))
        all_headers.append(("Content-Length", str(len(body))))

        head = (
            WARC_VERSION
            + "\r\n"
            + "".join(f"{name}: {value}\r\n" for name, value in all_headers)
            + "\r\n"
        )
        record = head.encode("utf-8") + body + b"\r\n\r\n"

        if not self.gzip:
            return record
        buffer = io.BytesIO()
        with gzip_module.GzipFile(fileobj=buffer, mode="wb", mtime=0) as member:
            member.write(record)
        return buffer.getvalue()
