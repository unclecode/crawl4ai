"""Internal/external link checks must ignore `user:password@` in a URL.

A crawl that starts at `https://user:pass@example.com/` is still a crawl of
example.com, so the absolute links to example.com on that page are internal.
"""

import unittest

from crawl4ai.content_scraping_strategy import LXMLWebScrapingStrategy
from crawl4ai.utils import get_base_domain, is_external_url, quick_extract_links

HTML = """
<html><body>
  <a href="/relative">Relative</a>
  <a href="https://example.com/absolute">Absolute</a>
  <a href="https://other.com/">Other</a>
</body></html>
"""


class TestBaseDomainUserinfo(unittest.TestCase):
    def test_get_base_domain_ignores_userinfo(self):
        for url, domain in (
            ("https://user:pass@example.com/a", "example.com"),
            ("https://user@example.com/a", "example.com"),
            ("https://user:pass@www.example.com:8443/a", "example.com"),
            ("https://user:pass@shop.example.co.uk/a", "example.co.uk"),
            ("https://first.last:pass@localhost:3000/a", "localhost"),
        ):
            with self.subTest(url=url):
                self.assertEqual(get_base_domain(url), domain)

    def test_link_with_userinfo_is_internal_to_its_own_domain(self):
        self.assertFalse(is_external_url("https://user:pass@example.com/a", "example.com"))

    def test_domain_in_the_userinfo_does_not_make_a_link_internal(self):
        self.assertTrue(is_external_url("https://example.com:pass@other.com/a", "example.com"))

    def test_prefetch_links_of_a_page_with_userinfo(self):
        links = quick_extract_links(HTML, "https://user:pass@example.com/")
        self.assertIn("https://example.com/absolute", [link["href"] for link in links["internal"]])
        self.assertEqual([link["href"] for link in links["external"]], ["https://other.com/"])

    def test_scraped_links_of_a_page_with_userinfo(self):
        links = LXMLWebScrapingStrategy().scrap("https://user:pass@example.com/", HTML).links
        self.assertIn("https://example.com/absolute", [link.href for link in links.internal])
        self.assertEqual([link.href for link in links.external], ["https://other.com/"])


if __name__ == "__main__":
    unittest.main()
