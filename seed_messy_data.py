"""Seed the HubSpot test portal with deliberately messy, fully invented data.

Reproducible mess: duplicates (email variants, company-name variants),
inconsistent titles/phones/countries, missing critical fields. Run once
before demos; the hygiene bot then has something real to clean.
"""
import argparse
import random

from faker import Faker

from app import config
from app.hubspot import HubSpot

fake = Faker()
Faker.seed(42)
random.seed(42)

COMPANIES = [
    ("BrightLoop", "brightloop-example.io", "SaaS", "usa"),
    ("Quartzlane", "quartzlane-example.com", "E-commerce", "US"),
    ("Fernworks", "fernworks-example.dev", "Software", "deutschland"),
    ("Holloway Logistics", "holloway-example.com", "", "the netherlands"),
    ("Saffron Analytics", "saffron-example.ai", "Technology", "u.s."),
    ("Copperfield Retail", "copperfield-example.shop", "", "uk"),
]
TITLE_MESS = ["vp, sales", "Sr. mktg mgr", "DIR of ops", "account exec",
              "head of biz dev", "ceo", "sr dev", ""]
PHONE_MESS = ["(555) 123-4567", "555.987.6543", "+1 555 222 3333",
              "5551112222", ""]


def main(count: int) -> None:
    crm = HubSpot(config.HUBSPOT_TOKEN)
    company_ids = []
    for name, domain, industry, country in COMPANIES:
        cid = crm.create("companies", {"name": name, "domain": domain,
                                       "industry": "", "country": country})
        company_ids.append((cid, name))
        # a duplicate company with a name variant and no domain
        if name in ("BrightLoop", "Copperfield Retail"):
            crm.create("companies", {"name": f"{name.upper()}, Inc", "country": ""})
    made = 0
    while made < count:
        first, last = fake.first_name(), fake.last_name()
        _, company = random.choice(company_ids)
        email = f"{first}.{last}@{fake.domain_name()}".lower()
        props = {
            "email": email, "firstname": first, "lastname": last,
            "jobtitle": random.choice(TITLE_MESS),
            "phone": random.choice(PHONE_MESS),
            "country": random.choice(["us", "USA", "United States", "uk", "", "in"]),
            "company": company,
        }
        crm.create("contacts", props)
        made += 1
        # every 6th contact gets a duplicate with a company-name variant
        if made % 6 == 0:
            dupe = dict(props)
            dupe["email"] = email.replace("@", "+alt@")
            dupe["company"] = company + " Inc."
            dupe["phone"] = ""
            crm.create("contacts", dupe)
            made += 1
    print(f"seeded ~{made} contacts and {len(COMPANIES)+2} companies of invented, messy data")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=60)
    main(parser.parse_args().count)
