"""Seed a HubSpot test portal with deliberately messy data.

Two modes:
  --source <csv>   use real company records (name/domain/industry/size columns)
                   so the demo portal looks like a real book of business.
  (default)        generate fictional companies with Faker.

In BOTH modes every *person* is fabricated. Real contact data is never read,
never written, and no company file is committed to this repo -- pass your own
with --source. That split matters: company names are business entities,
contact records are personal data.

The mess is deliberate and reproducible (seeded RNG): title/phone/country
format chaos, `+alt` email duplicates, company-name variants, case-variant
emails, and missing critical fields. Run this, then run the hygiene bot.
"""
import argparse
import csv
import random
import re
import sys

import httpx
from faker import Faker

from app import config

fake = Faker()
Faker.seed(42)
random.seed(42)

TITLE_MESS = ["vp, sales", "Sr. mktg mgr", "DIR of ops", "account exec",
              "head of biz dev", "ceo", "sr dev", "VP Sales", "", "cto",
              "sales mgr", "Chief Revenue Officer", "acct manager"]
PHONE_MESS = ["(555) 123-4567", "555.987.6543", "+1 555 222 3333",
              "5551112222", "555-444-9090", "+44 20 7946 0958", ""]
COUNTRY_MESS = ["us", "USA", "United States", "u.s.", "uk", "U.K.", "",
                "united states of america", "america", "canada", "CA"]

# Invented names on the reserved .example TLD. Do not reuse real company
# names here: a dirty headcount or city next to a real name reads as a fact.
FICTIONAL_COMPANIES = [
    ("Sample Harbor", "harbor.example", "SaaS"),
    ("Sample Pebble", "pebble.example", "E-commerce"),
    ("Sample Lark", "lark.example", "Software"),
    ("Sample Redwagon Freight", "redwagon.example", ""),
    ("Sample Kindling", "kindling.example", "Technology"),
    ("Sample Copperkettle", "copperkettle.example", ""),
    ("Sample North Clinic", "northclinic.example", "Hospital & Health Care"),
    ("Sample Tidepool Books", "tidepool.example", "Accounting"),
]


def load_companies(source: str | None, limit: int) -> list[tuple[str, str, str]]:
    if not source:
        return FICTIONAL_COMPANIES[:limit]
    seen, out = set(), []
    with open(source, encoding="utf-8-sig", errors="replace") as f:
        for row in csv.DictReader(f):
            name = (row.get("dl_company_name") or row.get("Company Name") or "").strip()
            domain = (row.get("dl_company_domain") or row.get("Company Website") or "").strip().lower()
            domain = re.sub(r"^https?://", "", domain).replace("www.", "").split("/")[0]
            industry = (row.get("dl_industry") or row.get("Industry") or "").strip()
            if not name or not domain or "." not in domain or domain in seen:
                continue
            seen.add(domain)
            out.append((name, domain, industry))
            if len(out) >= limit:
                break
    return out


class Seeder:
    def __init__(self, token: str):
        self._client = httpx.Client(base_url=config.HUBSPOT_BASE_URL,
                                    headers={"Authorization": f"Bearer {token}"},
                                    timeout=60)

    def archive_contacts_at(self, domains: set[str]) -> int:
        """Remove previously seeded contacts so the mess can be recreated.

        A hygiene demo is only repeatable if you can put the mess back: once
        the bot merges and normalizes, there is nothing left to show. Scoped
        strictly to the domains this seeder used, so nothing else is touched.
        """
        removed = 0
        for domain in domains:
            while True:
                found = self._client.post("/crm/v3/objects/contacts/search", json={
                    "filterGroups": [{"filters": [{
                        "propertyName": "email", "operator": "CONTAINS_TOKEN",
                        "value": f"*@{domain}"}]}],
                    "properties": ["email"], "limit": 100}).json()
                ids = [r["id"] for r in found.get("results", [])]
                if not ids:
                    break
                resp = self._client.post("/crm/v3/objects/contacts/batch/archive",
                                         json={"inputs": [{"id": i} for i in ids]})
                if resp.status_code >= 400:
                    print(f"  archive failed: {resp.text[:120]}", file=sys.stderr)
                    break
                removed += len(ids)
        return removed

    def batch_create(self, object_type: str, records: list[dict]) -> int:
        """Batch create, falling back to per-record creates on conflict.

        HubSpot fails an entire batch if any single record conflicts with an
        existing one, so a 409 anywhere would otherwise lose the other 99.
        """
        created = 0
        for i in range(0, len(records), 100):
            chunk = records[i:i + 100]
            resp = self._client.post(f"/crm/v3/objects/{object_type}/batch/create",
                                     json={"inputs": [{"properties": r} for r in chunk]})
            if resp.status_code < 400:
                created += len(resp.json().get("results", []))
                continue
            for record in chunk:               # salvage the non-conflicting ones
                one = self._client.post(f"/crm/v3/objects/{object_type}",
                                        json={"properties": record})
                if one.status_code < 400:
                    created += 1
                elif one.status_code != 409:
                    print(f"  create failed ({one.status_code}): {one.text[:120]}",
                          file=sys.stderr)
        return created


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", help="CSV of real companies (never committed)")
    parser.add_argument("--contacts", type=int, default=150)
    parser.add_argument("--companies", type=int, default=25)
    parser.add_argument("--reset", action="store_true",
                        help="archive previously seeded contacts first, so the "
                             "mess is recreated from scratch (repeatable demos)")
    args = parser.parse_args()

    companies = load_companies(args.source, args.companies)
    if not companies:
        sys.exit("no companies loaded")
    seeder = Seeder(config.HUBSPOT_TOKEN)

    if args.reset:
        removed = seeder.archive_contacts_at({domain for _, domain, _ in companies})
        print(f"reset: archived {removed} previously seeded contacts")

    company_records = []
    for name, domain, industry in companies:
        company_records.append({"name": name, "domain": domain,
                                "country": random.choice(COUNTRY_MESS),
                                "industry": ""})          # deliberately blank: backfill target
        if random.random() < 0.25:                        # duplicate w/ name variant, no domain
            variant = random.choice([f"{name.upper()}, Inc", f"{name} Inc.", f"{name}  "])
            company_records.append({"name": variant, "country": ""})
    n_companies = seeder.batch_create("companies", company_records)

    contact_records = []
    while len(contact_records) < args.contacts:
        first, last = fake.first_name(), fake.last_name()          # always fabricated
        name, domain, _ = random.choice(companies)
        email = f"{first}.{last}@{domain}".lower()
        record = {"email": email, "firstname": first, "lastname": last,
                  "jobtitle": random.choice(TITLE_MESS),
                  "phone": random.choice(PHONE_MESS),
                  "country": random.choice(COUNTRY_MESS),
                  "company": name}
        contact_records.append(record)
        roll = random.random()
        if roll < 0.10:                                   # +alt email duplicate
            contact_records.append(dict(record, email=email.replace("@", "+alt@"),
                                        company=f"{name} Inc.", phone="", jobtitle=""))
        elif roll < 0.18:
            # same human, filled a second form without the dot. HubSpot treats
            # emails case-insensitively, so a case variant would be rejected as
            # a conflict -- this is the duplicate shape that actually survives.
            contact_records.append(dict(record, email=f"{first}{last}@{domain}".lower(),
                                        country="", phone="", jobtitle=""))

    seen_emails, deduped = set(), []
    for record in contact_records:              # never send two identical emails
        key = record["email"].lower()
        if key not in seen_emails:
            seen_emails.add(key)
            deduped.append(record)
    n_contacts = seeder.batch_create("contacts", deduped[:args.contacts + 30])

    print(f"seeded {n_companies} companies and {n_contacts} contacts "
          f"({'real company names from ' + args.source if args.source else 'fictional companies'}; "
          "all people fabricated)")


if __name__ == "__main__":
    main()
