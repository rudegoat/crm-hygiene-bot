# crm-hygiene-bot

[![ci](https://github.com/rudegoat/crm-hygiene-bot/actions/workflows/ci.yml/badge.svg)](https://github.com/rudegoat/crm-hygiene-bot/actions/workflows/ci.yml)

Nightly CRM data-quality bot for HubSpot: detects and merges duplicates, normalizes titles/phones/countries, backfills gaps from sibling records — every change written to an audit trail. The hosted app is a live demo instance on demo data (invented contacts) against the real HubSpot API.

> 🌐 **Live demo instance on demo data:** [crm-hygiene-bot-one.vercel.app](https://crm-hygiene-bot-one.vercel.app) · 🎥 **Demo video:** _Loom coming soon_

## The problem

CRMs rot. Reps type "vp, sales" and "VP of Sales" into the same field, the same person signs up twice with a `+alt` email, "usa"/"US"/"United States" fragment every report, and nobody owns the cleanup. Dirty data quietly breaks routing, scoring, dashboards, and territory math.

This bot treats data quality as an automated nightly job instead of a quarterly intern project.

## What it does

```mermaid
flowchart TD
    A["Nightly cron<br/>or on-demand run"] --> SCAN["Paginate the whole portal<br/>contacts + companies"]

    SCAN --> AUDIT{"Audit - reads only"}
    AUDIT --> D["Duplicates<br/>email, then fuzzy name + company"]
    AUDIT --> F["Format violations<br/>titles, phones, countries"]
    AUDIT --> M["Missing critical fields"]
    D & F & M --> FIND["Findings"]

    FIND --> MODE{"Was --apply passed?"}
    MODE -->|"no - the default"| REPORT
    MODE -->|yes| SNAP["Snapshot every record<br/>about to be touched"]

    SNAP --> MERGE["Merge duplicates<br/>most complete record survives"]
    SNAP --> NORM["Normalize via mapping tables"]
    SNAP --> BACK["Backfill from the record's own company"]
    MERGE & NORM & BACK --> LOG[("audit_log.jsonl<br/>record, field, before, after, rule")]

    LOG --> REPORT["report.md + Slack summary"]
    SNAP -.->|"--rollback"| RESTORE["Restore overwritten field values"]
```

- **Dry-run by default.** `python -m app.runner` audits and reports without touching a record; `--apply` writes.
- **Merges use HubSpot's native merge endpoint** so activity history survives; the most-complete record is kept as primary.
- **Every change is logged** — record, field, before, after, and the rule that drove it. The report doubles as a change review.
- **Idempotent:** a second run right after a fix pass finds zero remaining findings (tested).
- **Missing data is flagged, never invented.** Backfill only copies from the record's own company; anything else goes to a human/enrichment queue.
- **Normalization is mapping-table driven** ([app/normalizers.py](app/normalizers.py)) — RevOps can extend rules without touching logic.

## Observed run (seeded demo portal)

Dry-run on the live demo instance (invented contacts, real HubSpot API):

| Metric | Value |
|---|---|
| Records scanned | 168 contacts, 168 companies |
| Findings | 876 |
| Field normalizations proposed | 341 (titles, phones, countries) |
| Duplicate merges detected | 147 |
| Missing critical fields flagged | 288 |
| Second consecutive run | 0 findings — fixes are idempotent |
| Dry-run writes | none, ever — a snapshot is only taken when a fix pass runs |

## Quickstart (mock mode — zero keys)

```bash
git clone https://github.com/rudegoat/crm-hygiene-bot
cd crm-hygiene-bot && python -m venv .venv && . .venv/Scripts/activate
pip install -r requirements.txt
pytest -q                      # offline suite incl. merge + idempotency tests
MOCK=true python -m app.runner # dry-run audit of the bundled messy snapshot
```

## Real mode

```bash
cp .env.example .env                       # add your HubSpot service key
python seed_messy_data.py                  # seed fictional companies + fabricated contacts
python seed_messy_data.py --source your.csv  # or seed real company names from your own CSV
python -m app.runner                       # dry-run against your portal
python -m app.runner --apply               # apply fixes (writes a snapshot first)
python -m app.runner --rollback .state/snapshots/<file>.json   # undo field changes
python seed_messy_data.py --source your.csv --reset            # recreate the mess for another demo
```

`--reset` archives previously seeded contacts before re-seeding. A hygiene demo is
only repeatable if the mess can be put back: after a fix pass there is nothing left
to find, which is the point but makes the second demo empty.

**Data policy:** every *person* the seeder creates is fabricated with Faker. `--source` reads
company-level columns only (name, domain, industry) and no company file is committed to this
repo — bring your own. Company names are business entities; contact records are personal data,
and the two are treated differently on purpose.

The nightly GitHub Actions run audits the seeded demo portal read-only and uploads the report as an artifact (also keeps a HubSpot dev portal from expiring); `workflow_dispatch` with `apply=true` runs a fix pass on that demo data. Web dashboard (`python -m app.main`) exposes the same runs behind an access key. `/docs`, `/redoc`, and `/openapi.json` stay off unless `ENABLE_API_DOCS` is set.

## Tools and APIs used

| Layer | What |
|---|---|
| CRM | HubSpot CRM API v3 — paginated reads, batch create, native merge endpoint, associations |
| Messaging | Slack Incoming Webhooks |
| Test data | Faker — every seeded person is fabricated |
| Key libraries | httpx, rapidfuzz (duplicate detection), tenacity (retry with backoff), python-dotenv |
| Language / runtime | Python 3.11+, FastAPI, Uvicorn |
| Hosting | Vercel serverless functions |
| CI | GitHub Actions (tests on push, scheduled health check) |
| Testing | pytest — full suite runs offline with no API keys |
| Scheduling | GitHub Actions cron for the nightly audit |

No LLM is used here either. Duplicate detection and normalization are
deterministic on purpose: a data-quality bot has to be explainable and
repeatable, and an audit trail is worth more than cleverness.

## License

MIT
