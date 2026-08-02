"""Duplicate detection: same logic family as the lead-pipeline repo.

Contacts duplicate when emails match case-insensitively, or when
name + company both fuzzy-match. Companies duplicate on domain or
fuzzy-normalized name.
"""
import re

from rapidfuzz import fuzz

_LEGAL_SUFFIXES = [
    "incorporated", "corporation", "limited", "company", "pty ltd", "pvt ltd",
    "corp", "inc", "llc", "llp", "ltd", "plc", "gmbh", "sas", "bv", "ab", "co",
]
FUZZY_THRESHOLD = 90


def normalize_company(name: str) -> str:
    s = re.sub(r"[^\w\s]", " ", (name or "").lower())
    s = re.sub(r"\s+", " ", s).strip()
    for suffix in _LEGAL_SUFFIXES:
        if s.endswith(" " + suffix):
            s = s[: -len(suffix) - 1].strip()
            break
    return s


def is_same_company(a: str, b: str) -> bool:
    na, nb = normalize_company(a), normalize_company(b)
    return bool(na and nb) and (na == nb or fuzz.token_sort_ratio(na, nb) >= FUZZY_THRESHOLD)


def is_same_person(a: dict, b: dict) -> bool:
    """a/b: {email, firstname, lastname, company}."""
    ea, eb = (a.get("email") or "").lower(), (b.get("email") or "").lower()
    if ea and eb and ea == eb:
        return True
    name_a = f"{a.get('firstname','')} {a.get('lastname','')}".strip().lower()
    name_b = f"{b.get('firstname','')} {b.get('lastname','')}".strip().lower()
    if not name_a or not name_b:
        return False
    names_match = fuzz.token_sort_ratio(name_a, name_b) >= 95
    return names_match and is_same_company(a.get("company", ""), b.get("company", ""))


def find_duplicate_groups(records: list[dict], same) -> list[list[dict]]:
    """Union-find style grouping; `same` is a pairwise predicate."""
    groups: list[list[dict]] = []
    for record in records:
        for group in groups:
            if any(same(record, member) for member in group):
                group.append(record)
                break
        else:
            groups.append([record])
    return [g for g in groups if len(g) > 1]


def completeness(record: dict) -> int:
    return sum(1 for v in record.values() if v not in ("", None))
