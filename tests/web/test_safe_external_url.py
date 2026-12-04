from bayios.application.imports.common import normalize_source_url
from bayios.web.templating import safe_external_url


def test_safe_external_url_allows_http_and_https() -> None:
    assert safe_external_url("https://example.com/x") == "https://example.com/x"
    assert safe_external_url("http://example.com") == "http://example.com"
    assert safe_external_url("HTTP://EXAMPLE.COM") == "HTTP://EXAMPLE.COM"


def test_safe_external_url_rejects_dangerous_schemes() -> None:
    assert safe_external_url("javascript:alert(1)") is None
    assert safe_external_url("data:text/html,<script>alert(1)</script>") is None
    assert safe_external_url("//evil.example.com") is None
    assert safe_external_url("vbscript:x") is None
    assert safe_external_url("") is None
    assert safe_external_url("   ") is None
    assert safe_external_url(None) is None


def test_normalize_source_url_matches_filter_behavior() -> None:
    assert normalize_source_url("https://example.com") == "https://example.com"
    assert normalize_source_url("  https://example.com  ") == "https://example.com"
    assert normalize_source_url("javascript:alert(1)") is None
    assert normalize_source_url("data:text/html,x") is None
    assert normalize_source_url("//example.com") is None
    assert normalize_source_url("") is None
    assert normalize_source_url(None) is None
    assert normalize_source_url("http://[") is None
    assert safe_external_url("http://[foo") is None
    assert normalize_source_url("http://example.com:bad") is None
    assert safe_external_url("http://example.com:65536") is None
