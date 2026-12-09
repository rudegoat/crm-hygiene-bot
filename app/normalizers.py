"""Field normalizers: mapping-table driven so RevOps can extend without code.

Each normalizer returns (normalized_value, rule_name) -- rule_name is ""
when the value was already clean.
"""
import re

TITLE_ABBREVIATIONS = {
    "vp": "VP", "svp": "SVP", "evp": "EVP", "avp": "AVP",
    "sr": "Senior", "sr.": "Senior", "jr": "Junior", "jr.": "Junior",
    "mgr": "Manager", "dir": "Director", "eng": "Engineer",
    "mktg": "Marketing", "ops": "Operations", "biz": "Business",
    "dev": "Developer", "acct": "Account", "exec": "Executive",
    "ceo": "CEO", "cto": "CTO", "cfo": "CFO", "cmo": "CMO", "coo": "COO",
    "cro": "CRO", "of": "of", "and": "and", "the": "the",
}

COUNTRY_MAP = {
    "us": "United States", "usa": "United States", "u.s.": "United States",
    "u.s.a.": "United States", "united states": "United States",
    "united states of america": "United States", "america": "United States",
    "uk": "United Kingdom", "u.k.": "United Kingdom", "great britain": "United Kingdom",
    "united kingdom": "United Kingdom", "england": "United Kingdom",
    "deutschland": "Germany", "germany": "Germany",
    "nl": "Netherlands", "the netherlands": "Netherlands", "holland": "Netherlands",
    "netherlands": "Netherlands",
    "in": "India", "india": "India",
    "ca": "Canada", "canada": "Canada",
    "fr": "France", "france": "France",
    "au": "Australia", "australia": "Australia",
    "se": "Sweden", "sweden": "Sweden",
}


# Multi-word titles that a token map gets wrong. "biz dev" is business
# development, not a developer. Applied before the token pass.
_TITLE_PHRASES = [
    (re.compile(r"\b(?:biz|business)\s+dev(?:elopment)?\b", re.I), "Business Development"),
]


def normalize_title(raw: str) -> tuple[str, str]:
    if not raw:
        return raw, ""
    text = raw.strip()
    for pattern, replacement in _TITLE_PHRASES:
        text = pattern.sub(replacement, text)
    # split on spaces and commas, expand abbreviations, title-case the rest
    tokens = re.split(r"[,\s]+", text)
    fixed = []
    for token in tokens:
        if not token:
            continue
        key = token.lower().strip(".")
        if key in TITLE_ABBREVIATIONS:
            fixed.append(TITLE_ABBREVIATIONS[key])
        elif token.isupper() and len(token) <= 4:
            fixed.append(token)          # keep acronyms like SDR, AE
        else:
            fixed.append(token[:1].upper() + token[1:].lower())
    normalized = " ".join(fixed)
    return (normalized, "title_format") if normalized != raw.strip() else (raw.strip(), "")


def normalize_phone(raw: str) -> tuple[str, str]:
    if not raw:
        return raw, ""
    digits = re.sub(r"[^\d+]", "", raw)
    if digits.startswith("+"):
        normalized = "+" + re.sub(r"\D", "", digits)
    elif len(re.sub(r"\D", "", digits)) == 10:      # bare US-style number
        normalized = "+1" + re.sub(r"\D", "", digits)
    else:
        normalized = "+" + re.sub(r"\D", "", digits)
    return (normalized, "phone_format") if normalized != raw.strip() else (raw.strip(), "")


def normalize_country(raw: str) -> tuple[str, str]:
    if not raw:
        return raw, ""
    mapped = COUNTRY_MAP.get(raw.strip().lower())
    if mapped and mapped != raw.strip():
        return mapped, "country_value"
    return raw.strip(), ""
