"""The class/id term adds nothing to a pruning score, but its weight still
counts in the total the score is divided by (#2782).

The expected values were recorded on develop before the dead
``max(0, class_score)`` calculation was removed. The two <div>s sit on either
side of the default 0.48 threshold, so the output changes if the weight is
dropped (the digest link comes back) or if the class/id penalty starts to count
(the sidebar link goes away).
"""

import pytest

from crawl4ai.content_filter_strategy import PruningContentFilter
from crawl4ai.content_filter_strategy_lxml import PruningContentFilterLXML
from crawl4ai.markdown_generation_strategy import DefaultMarkdownGenerator

PAGE = """<html><body>
<p>The council approved the road repair budget on Monday after a long public debate.</p>
<div class="digest"><a href="/news/2026/12/road-repair-budget-approved-by-the-city-council-after-debate?ref=digest">Read the full story</a></div>
<div class="sidebar" id="sidebar"><a href="/news/school-funding">School funding</a></div>
</body></html>"""

SCORES = {"body": 0.9144, "p": 1.2407, "digest": 0.4634, "sidebar": 0.4851, "a": 0.9708}

FIT_MARKDOWN = (
    "The council approved the road repair budget on Monday after a long public debate.\n"
    "[School funding](https://example.com/news/school-funding)\n"
)


@pytest.mark.filterwarnings("ignore::DeprecationWarning")
@pytest.mark.parametrize(
    "filter_class, method",
    [
        (PruningContentFilter, "_compute_composite_score"),
        (PruningContentFilterLXML, "_composite_score"),
    ],
)
def test_scores_and_fit_markdown_unchanged(monkeypatch, filter_class, method):
    scores = {}
    compute = getattr(filter_class, method)

    def record(self, node, *args):
        score = compute(self, node, *args)
        if isinstance(node, dict):  # the BeautifulSoup filter passes a metrics dict
            node = node["node"]
            name = " ".join(node.get("class", [])) or node.name
        else:
            name = node.get("class") or node.tag
        scores[name] = round(score, 4)
        return score

    monkeypatch.setattr(filter_class, method, record)
    result = DefaultMarkdownGenerator(content_filter=filter_class()).generate_markdown(
        PAGE, base_url="https://example.com"
    )

    assert scores == SCORES
    assert result.fit_markdown == FIT_MARKDOWN
