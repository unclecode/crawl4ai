import pytest

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy


@pytest.mark.parametrize(
    "length, matches, expected_bonus",
    [
        (2, 1, 1.0),
        (10, 10, 2.0),
        (11, 11, 2.0),
        (20, 5, 1.0),
        (20, 10, 2.0),
        (20, 20, 2.0),
    ],
)
def test_link_relevance_bonus(length, matches, expected_bonus):
    words = (
        "baking delicious sourdough bread every morning with fresh whole grain "
        "flour and natural yeast using simple techniques for home cooks"
    ).split()
    text = " ".join(words[:length])
    scraper = LXMLWebScrapingStrategy()

    def score(heading):
        html = f'<html><body><h1>{heading}</h1><a href="/page">{text}</a></body></html>'
        result = scraper.scrap("https://example.org/", html, score_links=True)
        assert result.success
        return result.links.internal[0].intrinsic_score

    bonus = score(" ".join(words[:matches])) - score("unrelated")
    assert bonus == expected_bonus
