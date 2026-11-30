"""Domain boundaries are compared on parsed hostnames, not URL text."""

import pytest

from common.urls import url_matches_domain


@pytest.mark.parametrize("url,expected", [
    ("https://example.com/path", True),
    ("https://EXAMPLE.COM.:443/path", True),
    ("https://user:password@example.com/path", True),
    ("https://www.example.com/path", False),
    ("https://notexample.com/path", False),
    ("https://example.com.evil.test/path", False),
    ("https://example.com@evil.test/path", False),
    ("https://evil.test/example.com", False),
    ("https://evil.test/?host=example.com", False),
    ("/example.com/path", False),
    ("https://example.com../path", False),
])
def test_exact_domain(url, expected):
    assert url_matches_domain(url, "example.com") is expected


@pytest.mark.parametrize("url,expected", [
    ("https://example.com", True),
    ("https://www.example.com", True),
    ("https://a.b.example.com", True),
    ("https://notexample.com", False),
    ("https://example.com.evil.test", False),
])
def test_subdomains_require_a_label_boundary(url, expected):
    assert url_matches_domain(url, "example.com", allow_subdomains=True) is expected


def test_malformed_url_remains_an_error():
    with pytest.raises(ValueError):
        url_matches_domain("https://[invalid", "example.com")


def test_empty_domain_cannot_match_a_missing_hostname():
    assert not url_matches_domain("/relative", "")
