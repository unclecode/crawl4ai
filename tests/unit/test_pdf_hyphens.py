"""PDF text keeps its spaced hyphens and closes up words broken at a line end.

`clean_pdf_text()` and `clean_pdf_text_to_html()` used to delete every
whitespace-hyphen-whitespace run, so "1 - 30 November" came back as
"130 November". Words hyphenated at a line end were joined with a space
("infor-" / "mation" -> "infor mation").

The end-to-end tests read a hand-crafted PDF through the documented
PDFCrawlerStrategy + PDFContentScrapingStrategy pairing.
"""

import asyncio
import html as html_lib
import re

import pytest

pytest.importorskip("pypdf")

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from crawl4ai import AsyncWebCrawler, CrawlerRunConfig
from crawl4ai.processors.pdf import PDFContentScrapingStrategy, PDFCrawlerStrategy
from crawl4ai.processors.pdf.processor import NaivePDFProcessorStrategy
from crawl4ai.processors.pdf.utils import clean_pdf_text, clean_pdf_text_to_html

# Page 2, after a title: neither the title nor the author-line heuristic applies.
TITLE = "Quarterly Financial Report\n\n"


def _markdown(body):
    return clean_pdf_text(2, TITLE + body).split("\n\n", 1)[1]


def _html_text(body):
    out = clean_pdf_text_to_html(2, TITLE + body).split("</h2>", 1)[1]
    return html_lib.unescape(re.sub(r"<[^>]+>", "", out)).strip()


both_formats = pytest.mark.parametrize("clean", [_markdown, _html_text])


def _write_pdf(path, pages):
    writer = PdfWriter()
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    for lines in pages:
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        shown = " 0 -16 Td ".join(f"({line}) Tj" for line in lines)
        stream.set_data(f"BT /F1 12 Tf 72 720 Td {shown} ET".encode("latin-1"))
        page[NameObject("/Contents")] = stream
    writer.write(path)
    return path


PDF_PAGES = [
    [
        "Billing period: 1 - 30 November 2026. Pay within 14 days.",
        "The plan covers teams of 5 - 8 people and costs $100 - $200 per",
        "month. See the infor-",
        "mation sheet.",
    ],
    ["Page two repeats the range split over two lines, 10 -", "20 units."],
]


def test_crawled_pdf_keeps_ranges(tmp_path):
    pdf = _write_pdf(tmp_path / "invoice.pdf", PDF_PAGES)

    async def crawl():
        async with AsyncWebCrawler(crawler_strategy=PDFCrawlerStrategy()) as crawler:
            return await crawler.arun(
                f"file://{pdf}",
                config=CrawlerRunConfig(
                    verbose=False, scraping_strategy=PDFContentScrapingStrategy()
                ),
            )

    result = asyncio.run(crawl())

    assert result.success, result.error_message
    for text in (result.markdown.raw_markdown, result.cleaned_html):
        assert "1 - 30 November 2026" in text
        assert "teams of 5 - 8 people" in text
        assert "$100 - $200 per month" in text
        assert "See the information sheet." in text
        assert "10 - 20 units" in text


def test_serial_and_batch_processing_agree(tmp_path):
    pdf = _write_pdf(tmp_path / "invoice.pdf", PDF_PAGES * 6)

    serial = NaivePDFProcessorStrategy(extract_images=False).process(pdf)
    batch = NaivePDFProcessorStrategy(extract_images=False).process_batch(pdf)

    assert "1 - 30 November 2026" in serial.pages[0].markdown
    assert [p.markdown for p in serial.pages] == [p.markdown for p in batch.pages]
    assert [p.html for p in serial.pages] == [p.html for p in batch.pages]


@both_formats
@pytest.mark.parametrize(
    "body, expected",
    [
        ("Open from 9 - 17 daily.", "Open from 9 - 17 daily."),
        # The hyphen can also be the last or first character of a line.
        ("Open from 9 -\n17 daily.", "Open from 9 - 17 daily."),
        ("Open from 9\n- 17 daily.", "Open from 9 - 17 daily."),
        ("Shopping list:\n- apples\n- pears", "Shopping list: - apples - pears"),
        ("A change of - 5 or -7 points", "A change of - 5 or -7 points"),
        ("Model A 41.2 - 3.5 - -\nModel B - 7", "Model A 41.2 - 3.5 - - Model B - 7"),
        ("total of\n-\nunits", "total of - units"),
    ],
)
def test_spaced_hyphen_is_kept(clean, body, expected):
    assert clean(body) == expected


def test_list_items_stay_separate_paragraphs():
    text = TITLE + "- apples\n\n- pears"
    assert clean_pdf_text(2, text).endswith("- apples\n\n- pears")
    html = clean_pdf_text_to_html(2, text)
    assert "<p>- apples</p>" in html and "<p>- pears</p>" in html


def test_spaced_hyphen_is_kept_in_headings():
    text = "Annual Report 2025 - 2026\n\n3 Results - Overview\n\nbody"
    assert "## Annual Report 2025 - 2026" in clean_pdf_text(2, text)
    assert "## Results - Overview" in clean_pdf_text(2, text)
    html = clean_pdf_text_to_html(2, text)
    assert "<h2>Annual Report 2025 - 2026</h2>" in html
    assert "<h2>Results - Overview</h2>" in html


@both_formats
@pytest.mark.parametrize(
    "body, expected",
    [
        # A broken word loses its hyphen.
        ("the infor-\nmation sheet", "the information sheet"),
        ("(modi-\nfied), then", "(modified), then"),
        # Compounds: more than one hyphen, or written out elsewhere on the page.
        ("the state-of-the-\nart model", "the state-of-the-art model"),
        ("a well-known fact, Well-\nknown.", "a well-known fact, Well-known."),
        ("a (zero-\nshot) test of zero-shot", "a (zero-shot) test of zero-shot"),
        # Known limit: nothing tells this compound from a broken word.
        ("a well-\nknown fact", "a wellknown fact"),
        # Not letter-hyphen-lowercase: the hyphen is part of the text.
        ("pages 2493-\n2537 of", "pages 2493-2537 of"),
        ("the GPT-\n3 model", "the GPT-3 model"),
        ("by Hatfield-\nDodds et al", "by Hatfield-Dodds et al"),
        ("a 16-\nshot test", "a 16-shot test"),
        # Page numbers such as "-12-", rules, and a break with nothing after it.
        ("-12-\nshell exits", "-12- shell exits"),
        ("--------\nnotes", "-------- notes"),
        ("ends in to-", "ends in to-"),
    ],
)
def test_line_end_hyphen(clean, body, expected):
    assert clean(body) == expected


@both_formats
@pytest.mark.parametrize(
    "body",
    [
        "A well-known fact about e-mail and 2024-01-31.",
        "Temperatures from -5 to -10 and 3-4 people.",
        "Open 9 – 17 daily, or not — it depends.",
    ],
)
def test_other_dashes_are_unchanged(clean, body):
    assert clean(body) == body
