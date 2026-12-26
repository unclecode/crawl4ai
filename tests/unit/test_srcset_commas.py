"""srcset candidates whose URLs contain commas are kept whole.

Image CDNs such as Cloudinary put commas inside the URL itself, e.g.
`/w_300,h_150,c_fill/sample.jpg`. parse_srcset() split on every comma, so
those candidates came back as broken pieces in `media.images`.
"""

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy, parse_srcset

CDN = "https://res.cloudinary.com/demo/image/upload"


def _image_srcs(img_html):
    html = (
        "<html><body><article><h1>Gallery</h1>"
        "<p>Some meaningful paragraph text that describes the gallery below.</p>"
        f"{img_html}"
        "<p>Another paragraph of meaningful content that follows the image.</p>"
        "</article></body></html>"
    )
    result = LXMLWebScrapingStrategy().scrap("https://example.com/gallery", html)
    return [(item.src, item.width) for item in result.media.images]


def test_scrap_keeps_commas_inside_srcset_urls():
    img = (
        f'<img src="{CDN}/w_800,h_400,c_fill/sample.jpg" '
        f'srcset="{CDN}/w_300,h_150,c_fill/sample.jpg 300w, '
        f'{CDN}/w_600,h_300,c_fill/sample.jpg 600w" '
        'alt="Sample photo" width="800" height="400">'
    )
    srcs = _image_srcs(img)
    assert (f"{CDN}/w_300,h_150,c_fill/sample.jpg", 300) in srcs
    assert (f"{CDN}/w_600,h_300,c_fill/sample.jpg", 600) in srcs
    assert not any(src in {"h_150", "c_fill/sample.jpg", "h_300"} for src, _ in srcs)
    assert not any(src.endswith(("/w_300", "/w_600")) for src, _ in srcs)


def test_scrap_keeps_commas_inside_picture_source_srcset():
    img = (
        "<picture>"
        f'<source srcset="{CDN}/w_400,h_200/sample.webp 400w, {CDN}/w_900,h_450/sample.webp 900w" type="image/webp">'
        f'<img src="{CDN}/sample.jpg" alt="Sample photo" width="800" height="400">'
        "</picture>"
    )
    srcs = [src for src, _ in _image_srcs(img)]
    assert f"{CDN}/w_400,h_200/sample.webp" in srcs
    assert f"{CDN}/w_900,h_450/sample.webp" in srcs


def test_plain_srcset_candidates_are_unchanged():
    assert parse_srcset("a.jpg 480w, b.jpg 800w") == [
        {"url": "a.jpg", "width": "480"},
        {"url": "b.jpg", "width": "800"},
    ]
    assert parse_srcset("a.jpg 1x,b.jpg 2x") == [
        {"url": "a.jpg", "width": None},
        {"url": "b.jpg", "width": None},
    ]
    assert parse_srcset("a.jpg, b.jpg, c.jpg") == [
        {"url": "a.jpg", "width": None},
        {"url": "b.jpg", "width": None},
        {"url": "c.jpg", "width": None},
    ]
    assert parse_srcset("a.jpg 480.5w") == [{"url": "a.jpg", "width": "480"}]
    assert parse_srcset("") == []


def test_data_url_commas_stay_in_the_candidate():
    assert parse_srcset("data:image/png;base64,iVBORw0KGgo= 1x, b.png 2x") == [
        {"url": "data:image/png;base64,iVBORw0KGgo=", "width": None},
        {"url": "b.png", "width": None},
    ]
