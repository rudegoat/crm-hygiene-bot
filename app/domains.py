"""Turn a bare host or a full URL into the company domain a run should use.

Paths, queries, and a leading www. are dropped. The caller fetches the public
homepage of what remains. Invalid text raises DomainError with a message that
is safe to show in the form: the original string is not echoed back.
"""
import re
from urllib.parse import urlsplit

_FRIENDLY = "Enter a domain like stripe.com, or a full URL. Paths are ignored."

# A DNS hostname. The last label has to be letters so bare IPs are rejected
# here, before anything is resolved or fetched.
_HOST = re.compile(
    r"^(?=.{1,253}$)"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,63}$"
)


class DomainError(ValueError):
    """The text is not a domain and not an http(s) URL."""


def normalize_domain(raw: str) -> str:
    """Return the lowercase host, without a leading www.

    Accepts stripe.com, www.stripe.com, and https://stripe.com/about.
    """
    text = (raw or "").strip()
    if not text or any(ch.isspace() for ch in text) or len(text) > 300:
        raise DomainError(_FRIENDLY)
    lowered = text.lower()
    if lowered.startswith(("javascript:", "data:", "file:", "mailto:")):
        raise DomainError(_FRIENDLY)
    candidate = text if "://" in text else "https://" + text
    parts = urlsplit(candidate)
    if parts.scheme not in {"http", "https"} or parts.username or parts.password:
        raise DomainError(_FRIENDLY)
    host = (parts.hostname or "").rstrip(".").lower()
    if host.startswith("www."):
        host = host[4:]
    if not host or not _HOST.fullmatch(host):
        raise DomainError(_FRIENDLY)
    return host
