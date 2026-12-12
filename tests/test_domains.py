import pytest

from app.domains import DomainError, normalize_domain


@pytest.mark.parametrize("raw, host", [
    ("stripe.com", "stripe.com"),
    ("WWW.STRIPE.COM", "stripe.com"),
    ("www.contenttorque.com", "contenttorque.com"),
    ("https://www.contenttorque.com/pricing?ref=1", "contenttorque.com"),
    ("http://contenttorque.com", "contenttorque.com"),
    ("https://stripe.com/about/", "stripe.com"),
    ("  shopify.com/ ", "shopify.com"),
    ("https://www.ibm.com/contact/global", "ibm.com"),
])
def test_accepts_bare_domains_www_hosts_and_urls(raw, host):
    assert normalize_domain(raw) == host


@pytest.mark.parametrize("raw", [
    "",
    "   ",
    "not a url",
    "hello",
    "javascript:alert(1)",
    "data:text/html,hi",
    "http://localhost/admin",
    "http://127.0.0.1/latest",
    "https://169.254.169.254/",
    "https://user:pass@stripe.com/",
    "ftp://stripe.com",
])
def test_rejects_text_that_is_not_a_public_hostname(raw):
    with pytest.raises(DomainError) as exc:
        normalize_domain(raw)
    message = str(exc.value)
    assert "stripe.com" in message
    assert "alert" not in message
    assert "127.0.0.1" not in message
    assert "pass" not in message
