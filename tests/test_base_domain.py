import unittest

from crawl4ai.utils import get_base_domain, is_external_url


class TestGetBaseDomain(unittest.TestCase):
    def test_plain_and_subdomain_hosts(self):
        self.assertEqual(get_base_domain("https://example.com/a"), "example.com")
        self.assertEqual(get_base_domain("https://www.example.com/a"), "example.com")
        self.assertEqual(get_base_domain("https://sub.example.co.uk/a"), "example.co.uk")
        self.assertEqual(get_base_domain("https://example.com./a"), "example.com")

    def test_userinfo_and_port_are_not_the_domain(self):
        self.assertEqual(
            get_base_domain("https://user:pass@example.com:8443/a"), "example.com"
        )

    def test_ip_addresses_are_their_own_base_domain(self):
        self.assertEqual(get_base_domain("http://127.0.0.1:8000/a"), "127.0.0.1")
        self.assertEqual(get_base_domain("http://10.0.0.1/a"), "10.0.0.1")
        self.assertEqual(get_base_domain("https://[::1]:8000/a"), "::1")

    def test_single_label_and_relative_urls(self):
        self.assertEqual(get_base_domain("http://localhost:8000/a"), "localhost")
        self.assertEqual(get_base_domain("/relative/path"), "")


class TestIsExternalUrl(unittest.TestCase):
    def test_same_site_urls_are_internal(self):
        base = get_base_domain("https://example.com/")
        self.assertFalse(is_external_url("https://sub.example.com/a", base))
        self.assertFalse(is_external_url("https://user:pass@example.com/a", base))
        self.assertFalse(is_external_url("https://www.example.com./a", base))

    def test_other_hosts_are_external(self):
        base = get_base_domain("https://example.com/")
        self.assertTrue(is_external_url("https://example.com.evil.com/a", base))
        self.assertTrue(is_external_url("https://example.com@evil.com/a", base))

    def test_ip_hosts_compare_by_address(self):
        base = get_base_domain("http://127.0.0.1:8000/")
        self.assertFalse(is_external_url("http://127.0.0.1:9000/a", base))
        self.assertTrue(is_external_url("http://10.0.0.1/a", base))

        base = get_base_domain("https://[::1]:8000/")
        self.assertFalse(is_external_url("https://[::1]:9000/a", base))
        self.assertTrue(is_external_url("https://[::2]/a", base))


if __name__ == "__main__":
    unittest.main()
