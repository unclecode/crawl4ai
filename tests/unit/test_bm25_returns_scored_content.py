"""BM25ContentFilter must return the content it scored, not the element that
happened to close the chunk (#2646).

A chunk's text runs until a non-inline element closes, and that closing element
was returned. On legacy markup it's a footnote marker like <font>4</font>, so
the scored paragraph came back as "4".
"""

from crawl4ai.content_filter_strategy import BM25ContentFilter

# Enough other paragraphs for BM25 scores to clear the default threshold
OTHER = "".join(f"<p>Paragraph {i} is about topic{i} and nothing else, topic{i} again.</p>" for i in range(15))

# paulgraham.com style: paragraphs are loose text in one <font>, split by <br>
LEGACY = f"""<html><body><table><tr><td><font size="2" face="verdana">
Earlier in the essay.<br><br>
Archimedes was a mathematician who studied the lever and the <a href="/pi.html">value of pi</a>
with great care<font color="#999999">4</font>
<br><br>Text after the footnote is about baking bread.
</font></td></tr></table>{OTHER}</body></html>"""

# quotes.toscrape.com style: the tags <div> closes the quote's chunk
QUOTE = f"""<html><body>{OTHER}
<div class="quote"><span class="text">The world as we have created it is a process of our thinking.</span>
<span>by <small class="author">Albert Einstein</small></span>
<div class="tags">Tags: <a href="/tag/change">change</a> <a href="/tag/thinking">thinking</a></div></div>
</body></html>"""


def test_legacy_paragraph_returned_with_its_markup():
    out = BM25ContentFilter(user_query="Archimedes").filter_content(LEGACY)
    assert len(out) == 1, out
    assert "Archimedes was a mathematician" in out[0]
    assert '<a href="/pi.html">value of pi</a>' in out[0]
    assert "baking" not in out[0]  # not the whole <font>


def test_quote_returned_whole_not_its_tag_line():
    out = BM25ContentFilter(user_query="Albert Einstein world thinking").filter_content(QUOTE)
    assert len(out) == 1, out
    assert out[0].startswith("<div>")
    assert "The world as we have created it" in out[0] and "Albert Einstein" in out[0]


def test_plain_paragraph_keeps_its_element():
    html = f"<html><body>{OTHER}<h2>Archimedes and the lever</h2></body></html>"
    assert BM25ContentFilter(user_query="Archimedes lever").filter_content(html) == [
        "<h2>Archimedes and the lever</h2>"
    ]


def test_excluded_match_does_not_hide_later_paragraph():
    text = "Archimedes and the lever"
    aside = f"<aside>{text}</aside>"
    paragraph = f"<p>{text}</p>"
    content_filter = BM25ContentFilter(
        user_query="Archimedes", use_stemming=False, bm25_threshold=0.1
    )

    html = f"<body>{aside}{paragraph}{paragraph}{OTHER}</body>"
    assert content_filter.filter_content(html) == [paragraph]
    assert content_filter.filter_content(f"<body>{aside}{OTHER}</body>") == []
