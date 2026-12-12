import socket

import pytest

from app.public_audit import (
    PublicPageError,
    _assert_public_host,
    audit_html,
    fetch_homepage,
)

STRIPE = """
<html><head><title>Stripe | Financial Infrastructure to Grow Your Revenue</title></head>
<body>
<p>CA residents: +1 888 926 2289</p>
<p>United States (English)</p>
<p>North America dipped 4% in August.</p>
</body></html>
"""

APPLE = """
<html><head><title>Apple</title></head>
<body>
<p>Or call 1-800-MY-APPLE (1-800-692-7753).</p>
<p>issued by Goldman Sachs Bank USA, Salt Lake City Branch.</p>
<p>United States (English)</p>
</body></html>
"""

SHOPIFY = """
<html><head><title>Shopify</title></head>
<body>
<p>USA | English</p>
<p>UK | English</p>
<p>Germany | Deutsch</p>
<p>Netherlands | Nederlands</p>
</body></html>
"""

IBM = """
<html><head><title>IBM</title></head>
<body>
<p>IBM Deutschland GmbH (100%)</p>
<p>IBM Central Holding GmbH, Deutschland (89,35%)</p>
<p>IBM World Trade Corp., USA (10,65%)</p>
<p>General: Toll Free : 1-800-426-4968</p>
</body></html>
"""

NOTION = """
<html><head><title>Notion</title></head>
<body><p>English (UK)</p><p>English (US)</p></body></html>
"""


def _fields(result):
    return [(row["field"], row["before"], row["after"], row["rule"]) for row in result["rows"]]


def test_stripe_snippet_normalizes_the_published_phone_only():
    result = audit_html("www.stripe.com", STRIPE, "https://stripe.com/")
    assert result["domain"] == "stripe.com"
    assert result["writes_enabled"] is False
    assert result["would_write"] == []
    assert result["page_title"].startswith("Stripe")
    assert _fields(result) == [
        ("phone", "+1 888 926 2289", "+18889262289", "phone_format"),
    ]
    assert all(row["before"].lower() != "america" for row in result["rows"])
    unchanged = {item["value"] for item in result["unchanged"]}
    assert "United States" in unchanged
    assert result["note"]
    assert "No people" in result["note"]


def test_apple_snippet_keeps_bank_usa_out_of_the_country_field():
    result = audit_html("apple.com", APPLE, "https://www.apple.com/")
    befores = [row["before"] for row in result["rows"]]
    assert "1-800-692-7753" in befores
    assert "USA" not in befores


def test_shopify_region_labels_and_ibm_imprint_are_scoped():
    shop = audit_html("shopify.com", SHOPIFY, "https://www.shopify.com/")
    assert ("country", "USA", "United States", "country_value") in _fields(shop)
    assert ("country", "UK", "United Kingdom", "country_value") in _fields(shop)
    assert "Germany" not in [row["before"] for row in shop["rows"]]
    ibm = audit_html("ibm.com", IBM, "https://www.ibm.com/")
    befores = [row["before"] for row in ibm["rows"]]
    assert befores.count("Deutschland") == 1
    assert "USA" in befores
    assert "1-800-426-4968" in befores
    imprint = next(row for row in ibm["rows"] if row["before"] == "Deutschland")
    assert "GmbH" not in imprint["before"]
    assert imprint["after"] == "Germany"


def test_locale_in_parentheses_is_not_a_country_field():
    result = audit_html("notion.so", NOTION, "https://www.notion.com/")
    assert result["rows"] == []


def test_private_resolution_is_rejected_before_a_connection(monkeypatch):
    def fake_getaddrinfo(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("169.254.169.254", 443))]

    monkeypatch.setattr("app.public_audit.socket.getaddrinfo", fake_getaddrinfo)
    with pytest.raises(PublicPageError) as exc:
        _assert_public_host("stripe.com")
    assert "can't be checked" in str(exc.value)


def test_fetch_does_not_call_http_for_a_private_address(monkeypatch):
    def fake_getaddrinfo(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443))]

    monkeypatch.setattr("app.public_audit.socket.getaddrinfo", fake_getaddrinfo)

    def boom(*_args, **_kwargs):
        raise AssertionError("http client should not be constructed")

    monkeypatch.setattr("app.public_audit.httpx.Client", boom)
    with pytest.raises(PublicPageError):
        fetch_homepage("stripe.com")
