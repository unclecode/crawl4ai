"""PDF text order across lines that the formatters emit separately."""

import pytest

from crawl4ai import AsyncWebCrawler, CacheMode, CrawlerRunConfig
from crawl4ai.processors.pdf import PDFContentScrapingStrategy, PDFCrawlerStrategy
from crawl4ai.processors.pdf.utils import clean_pdf_text, clean_pdf_text_to_html


@pytest.mark.parametrize("render", [clean_pdf_text_to_html, clean_pdf_text])
@pytest.mark.parametrize(
    "line", ["Work Experience", "† Example University", "{contact}@example.org"]
)
def test_separately_formatted_line_follows_pending_body(render, line):
    before, after = "body text before the line", "body text after the line"
    rendered = render(1, f"Quarterly Report Summary\n{before}\n{line}\n{after}")

    assert (
        rendered.index(before) < rendered.index(line) < rendered.index(after)
    ), rendered


@pytest.mark.parametrize("render", [clean_pdf_text_to_html, clean_pdf_text])
def test_later_page_title_case_line_stays_in_body(render):
    rendered = render(
        2, "Quarterly Report Summary\nbody before\nWork Experience\nbody after"
    )

    assert "body before Work Experience body after" in rendered


@pytest.mark.asyncio
async def test_pdf_crawl_keeps_body_between_first_page_headings(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    lines = (
        "Candidate profile for the open backend role.",
        "Work Experience",
        "Led the billing team at Acme for six years.",
        "Education",
        "Studied computer science at a state university.",
        "Skills",
        "Writes Python, Go and SQL.",
    )
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    )
                }
            )
        }
    )
    stream = DecodedStreamObject()
    text = "0 -16 Td\n".join(f"({line}) Tj\n" for line in lines)
    stream.set_data(f"BT /F1 12 Tf 72 720 Td\n{text}ET".encode("ascii"))
    page.replace_contents(stream)
    path = tmp_path / "resume.pdf"
    writer.write(path)

    config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        scraping_strategy=PDFContentScrapingStrategy(extract_images=False),
        verbose=False,
    )
    async with AsyncWebCrawler(crawler_strategy=PDFCrawlerStrategy()) as crawler:
        result = await crawler.arun(path.as_uri(), config=config)

    assert result.success, result.error_message
    for output in (result.cleaned_html, result.markdown.raw_markdown):
        positions = [output.index(line) for line in lines]
        assert positions == sorted(positions), output
