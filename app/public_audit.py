"""Run the phone and country rules on a company's public homepage.

This path does not call HubSpot, Slack, or a model. It reads at most one
megabyte of the homepage, copies phone numbers and country tokens that are
actually on the page, and proposes a change only when a normalizer would
rewrite that exact string. It does not invent people, headcount, or industry.

Country matching is deliberately narrow. "North America", "Bank USA", a
locale such as "English (UK)", and a legal name such as "IBM Deutschland
GmbH" are not country fields.
"""
import ipaddress
import logging
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from app.domains import normalize_domain
from app.normalizers import normalize_country, normalize_phone

log = logging.getLogger(__name__)

MAX_BYTES = 1_000_000
TIMEOUT = 8.0
MAX_REDIRECTS = 3
MAX_ROWS = 8
USER_AGENT = "crm-hygiene-bot/1.0 (demo public-page check)"

_BLOCKED_SUFFIXES = (".local", ".localhost", ".internal", ".localdomain")
_BLOCKED_HOSTS = {"localhost", "metadata.google.internal"}

# Longest first so "united states" wins over a shorter alias inside it.
_COUNTRY_PHRASES = (
    "united states of america",
    "united states",
    "united kingdom",
    "great britain",
    "the netherlands",
    "u.s.a.",
    "u.s.",
    "u.k.",
    "deutschland",
    "usa",
    "uk",
)
_SHORT_CODES = {"usa", "uk", "u.s.", "u.k.", "u.s.a."}
_BAD_BEFORE = {"north", "south", "latin", "central", "bank"}
_LEGAL_AFTER = {
    "gmbh", "inc", "corp", "llc", "ltd", "corporation", "limited",
    "plc", "ag", "bv", "nv", "co", "company",
}

_PHONE_RES = (
    re.compile(r"\+\d{1,3}(?:[\s.\-\u2013]\d{2,4}){2,4}"),
    re.compile(r"(?<!\d)1[\s.\-\u2013]\d{3}[\s.\-\u2013]\d{3}[\s.\-\u2013]\d{4}(?!\d)"),
    re.compile(r"\(\d{3}\)\s*\d{3}[\s.\-\u2013]\d{4}"),
    re.compile(r"(?<!\d)\d{3}[\s.\-\u2013]\d{3}[\s.\-\u2013]\d{4}(?!\d)"),
)
_PHONE_CONTEXT = re.compile(r"phone|tel|call|toll|fax|support|contact", re.I)


class PublicPageError(Exception):
    """A homepage could not be read. The message is safe to show."""


class _PageText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = 0
        self.parts: list[str] = []
        self.tels: list[str] = []
        self.title: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg", "template"}:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        href = ""
        for key, value in attrs:
            if key.lower() == "href":
                href = value or ""
        if href.lower().startswith("tel:"):
            self.tels.append(href[4:].split("?")[0].strip())

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript", "svg", "template"} and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title.append(data)
            return
        if self.skip or not data or not data.strip():
            return
        self.parts.append(data.strip())


def _phrase_pattern(phrase: str) -> re.Pattern:
    body = re.escape(phrase).replace(r"\ ", r"\s+")
    return re.compile(rf"(?<![A-Za-z0-9]){body}(?![A-Za-z0-9])", re.I)


_COUNTRY_RES = tuple((phrase, _phrase_pattern(phrase)) for phrase in _COUNTRY_PHRASES)


def _assert_public_host(host: str) -> None:
    """Reject names that resolve to a non-public address before connecting."""
    cleaned = (host or "").rstrip(".").lower()
    if not cleaned or cleaned in _BLOCKED_HOSTS or cleaned.endswith(_BLOCKED_SUFFIXES):
        raise PublicPageError("That domain can't be checked from this demo.")
    try:
        infos = socket.getaddrinfo(cleaned, 443, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise PublicPageError("That domain can't be checked from this demo.")
    if not infos:
        raise PublicPageError("That domain can't be checked from this demo.")
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            raise PublicPageError("That domain can't be checked from this demo.")
        if (not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            raise PublicPageError("That domain can't be checked from this demo.")


def _fetch_once(url: str) -> tuple[str, str]:
    current = url
    first = urlsplit(current)
    if first.scheme != "https" or not first.hostname:
        raise PublicPageError("That site didn't return a page we could read. Nothing was written.")
    # Resolve before opening a connection so a private address never gets a socket.
    _assert_public_host(first.hostname)
    with httpx.Client(timeout=TIMEOUT, follow_redirects=False,
                      headers={"User-Agent": USER_AGENT, "Accept": "text/html"}) as client:
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(current)
            if parts.scheme != "https" or not parts.hostname:
                raise PublicPageError("That site didn't return a page we could read. Nothing was written.")
            if parts.hostname != first.hostname:
                _assert_public_host(parts.hostname)
            try:
                response = client.get(current)
            except httpx.HTTPError:
                raise PublicPageError("That site didn't return a page we could read. Nothing was written.")
            if response.status_code in {301, 302, 303, 307, 308}:
                location = response.headers.get("location") or ""
                if not location:
                    raise PublicPageError("That site didn't return a page we could read. Nothing was written.")
                current = urljoin(current, location)
                continue
            if response.status_code != 200:
                raise PublicPageError("That site didn't return a page we could read. Nothing was written.")
            ctype = (response.headers.get("content-type") or "").lower()
            if "html" not in ctype:
                raise PublicPageError("That site didn't return a page we could read. Nothing was written.")
            text = response.content[:MAX_BYTES].decode(response.encoding or "utf-8", errors="replace")
            final = str(response.url)
            log.info("public page read %s status=%s bytes=%s",
                     urlsplit(final).hostname, response.status_code, min(len(response.content), MAX_BYTES))
            return text, final
    raise PublicPageError("That site didn't return a page we could read. Nothing was written.")


def fetch_homepage(domain: str) -> tuple[str, str]:
    """GET https://domain/ and, if that fails, https://www.domain/."""
    host = normalize_domain(domain)
    try:
        return _fetch_once(f"https://{host}/")
    except PublicPageError:
        return _fetch_once(f"https://www.{host}/")


def _quote(text: str, start: int, end: int) -> str:
    """A short excerpt around a match. A cut that lands mid-word moves to a space."""
    left = max(0, start - 70)
    right = min(len(text), end + 70)
    if left > 0 and not text[left - 1].isspace():
        while left < start and not text[left].isspace():
            left += 1
        while left < start and text[left].isspace():
            left += 1
    if right < len(text) and not text[right].isspace():
        while right > end and not text[right - 1].isspace():
            right -= 1
    snippet = re.sub(r"\s+", " ", text[left:right]).strip()
    if len(snippet) > 180:
        snippet = snippet[:177].rstrip() + "..."
    return snippet


def _previous_word(text: str, start: int) -> str:
    match = re.search(r"([A-Za-z][A-Za-z.&-]*)[^A-Za-z]*$", text[:start])
    return match.group(1).lower().strip(".") if match else ""


def _next_word(text: str, end: int) -> str:
    match = re.search(r"^[^A-Za-z]*([A-Za-z][A-Za-z.&-]*)", text[end:])
    return match.group(1).lower().strip(".") if match else ""


def _country_rejected(text: str, phrase: str, start: int, end: int) -> bool:
    if _previous_word(text, start) in _BAD_BEFORE:
        return True
    if _next_word(text, end) in _LEGAL_AFTER:
        return True
    if phrase in _SHORT_CODES and re.search(r"\(\s*$", text[:start]):
        return True
    return False


def _phone_grounded(text: str, raw: str, start: int, end: int) -> bool:
    stripped = raw.lstrip()
    if stripped.startswith("+") or stripped.startswith("(") or stripped.startswith("1"):
        return True
    window = text[max(0, start - 60):min(len(text), end + 40)]
    return bool(_PHONE_CONTEXT.search(window))


def _add_row(rows: list[dict], seen: set, domain: str, field: str,
             before: str, after: str, rule: str, quote: str) -> None:
    key = (field, before.strip().lower())
    if key in seen or len(rows) >= MAX_ROWS:
        return
    seen.add(key)
    rows.append({
        "kind": "normalize",
        "status": "Normalize",
        "record": domain,
        "record_id": "",
        "field": field,
        "before": before.strip(),
        "after": after,
        "rule": rule,
        "quote": quote,
    })


def audit_html(domain: str, html: str, source_url: str) -> dict:
    """Normalize strings copied from HTML. `domain` is already a bare host."""
    host = normalize_domain(domain)
    parser = _PageText()
    parser.feed(html or "")
    text = "\n".join(parser.parts)
    title = re.sub(r"\s+", " ", " ".join(parser.title)).strip()[:180]
    rows: list[dict] = []
    seen: set = set()
    unchanged: list[dict] = []
    unchanged_seen: set = set()
    occupied: list[tuple[int, int]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(not (end <= left or start >= right) for left, right in occupied)

    def remember_unchanged(field: str, value: str) -> None:
        key = (field, value.strip().lower())
        if key in unchanged_seen or len(unchanged) >= MAX_ROWS:
            return
        unchanged_seen.add(key)
        unchanged.append({"field": field, "value": value.strip()})

    phone_hits = []
    for pattern in _PHONE_RES:
        for match in pattern.finditer(text):
            raw = match.group(0).strip()
            if raw and _phone_grounded(text, raw, match.start(), match.end()):
                phone_hits.append((match.end() - match.start(), match.start(), match.end(), raw))
    phone_hits.sort(reverse=True)
    for _length, start, end, raw in phone_hits:
        if overlaps(start, end):
            continue
        occupied.append((start, end))
        proposed, rule = normalize_phone(raw)
        if rule and proposed:
            _add_row(rows, seen, host, "phone", raw, proposed, rule, _quote(text, start, end))
        else:
            remember_unchanged("phone", raw)

    for raw in parser.tels:
        proposed, rule = normalize_phone(raw)
        if rule and proposed:
            _add_row(rows, seen, host, "phone", raw, proposed, rule, raw.strip()[:140])
        elif raw.strip():
            remember_unchanged("phone", raw)

    for phrase, pattern in _COUNTRY_RES:
        for match in pattern.finditer(text):
            if overlaps(match.start(), match.end()):
                continue
            if _country_rejected(text, phrase, match.start(), match.end()):
                continue
            occupied.append((match.start(), match.end()))
            raw = re.sub(r"\s+", " ", match.group(0)).strip()
            proposed, rule = normalize_country(raw)
            if rule and proposed:
                _add_row(rows, seen, host, "country", raw, proposed, rule,
                         _quote(text, match.start(), match.end()))
            elif raw:
                remember_unchanged("country", raw)

    return {
        "mode": "public_page",
        "domain": host,
        "source_url": source_url,
        "page_title": title,
        "contacts": 0,
        "companies": 1,
        "findings": len(rows),
        "normalized": len(rows),
        "merged": 0,
        "skipped_missing": 0,
        "dry_run": True,
        "writes_enabled": False,
        "writes_applied": False,
        "slack_posted": False,
        "would_write": [],
        "would_write_total": 0,
        "rows": rows,
        "rows_total": len(rows),
        "unchanged": unchanged,
        "input_cap_bytes": MAX_BYTES,
        "note": ("Strings copied from the public homepage and passed through the "
                 "phone and country rules. No people, headcount, or industry were added. "
                 "Nothing was written to HubSpot or Slack."),
    }


def audit_public_page(domain: str) -> dict:
    host = normalize_domain(domain)
    html, source_url = fetch_homepage(host)
    return audit_html(host, html, source_url)
