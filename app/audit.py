"""Audit: scan the portal and emit Findings. Read-only -- fixes.py acts on it."""
from dataclasses import dataclass, field as dc_field

from app.dedupe import completeness, find_duplicate_groups, is_same_company, is_same_person
from app.normalizers import normalize_country, normalize_phone, normalize_title

CRITICAL_CONTACT_FIELDS = ["jobtitle", "country"]
CRITICAL_COMPANY_FIELDS = ["industry", "country"]


@dataclass
class Finding:
    kind: str            # normalize | missing | duplicate
    object_type: str     # contacts | companies
    record_id: str
    label: str           # human-readable record label
    field: str = ""
    current: str = ""
    proposed: str = ""
    rule: str = ""
    merge_into: str = "" # duplicate: id of the primary record
    details: dict = dc_field(default_factory=dict)


def audit_contacts(contacts: list[dict]) -> list[Finding]:
    findings = []
    for c in contacts:
        label = c.get("email") or f"{c.get('firstname','')} {c.get('lastname','')}".strip()
        for fname, normalizer in [("jobtitle", normalize_title),
                                  ("phone", normalize_phone),
                                  ("country", normalize_country)]:
            proposed, rule = normalizer(c.get(fname, ""))
            if rule:
                findings.append(Finding("normalize", "contacts", c["id"], label,
                                        fname, c.get(fname, ""), proposed, rule))
        for fname in CRITICAL_CONTACT_FIELDS:
            if not c.get(fname):
                findings.append(Finding("missing", "contacts", c["id"], label, fname))

    for group in find_duplicate_groups(contacts, is_same_person):
        primary = max(group, key=completeness)
        for dupe in group:
            if dupe["id"] != primary["id"]:
                findings.append(Finding(
                    "duplicate", "contacts", dupe["id"],
                    dupe.get("email") or dupe["id"],
                    merge_into=primary["id"],
                    details={"primary": primary.get("email") or primary["id"]}))
    return findings


def audit_companies(companies: list[dict]) -> list[Finding]:
    findings = []
    for c in companies:
        label = c.get("name") or c.get("domain") or c["id"]
        proposed, rule = normalize_country(c.get("country", ""))
        if rule:
            findings.append(Finding("normalize", "companies", c["id"], label,
                                    "country", c.get("country", ""), proposed, rule))
        for fname in CRITICAL_COMPANY_FIELDS:
            if not c.get(fname):
                findings.append(Finding("missing", "companies", c["id"], label, fname))

    def same(a, b):
        if a.get("domain") and b.get("domain"):
            return a["domain"].lower() == b["domain"].lower()
        return is_same_company(a.get("name", ""), b.get("name", ""))

    for group in find_duplicate_groups(companies, same):
        primary = max(group, key=completeness)
        for dupe in group:
            if dupe["id"] != primary["id"]:
                findings.append(Finding(
                    "duplicate", "companies", dupe["id"],
                    dupe.get("name") or dupe["id"],
                    merge_into=primary["id"],
                    details={"primary": primary.get("name") or primary["id"]}))
    return findings


def backfill_candidates(contacts: list[dict], companies: list[dict]) -> list[Finding]:
    """Fill a contact's missing country from their company's country."""
    by_name = {c.get("name", "").lower(): c for c in companies if c.get("name")}
    findings = []
    for contact in contacts:
        if contact.get("country"):
            continue
        company = by_name.get(contact.get("company", "").lower())
        if company is None:
            for name, candidate in by_name.items():
                if is_same_company(contact.get("company", ""), name):
                    company = candidate
                    break
        if company and company.get("country"):
            normalized, _ = normalize_country(company["country"])
            findings.append(Finding(
                "normalize", "contacts", contact["id"],
                contact.get("email") or contact["id"], "country",
                "", normalized, "backfill_from_company",
                details={"from_company": company.get("name", "")}))
    return findings
