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

- **Dry-run by default.** `python -m app.runner` audits and reports without touching a record. `--apply` writes only when `ENABLE_WRITES=true`. With the flag off, the run still reports and prints `would write:` lines. It does not update HubSpot and it does not post to Slack, including on a dry run.
- **Merges use HubSpot's native merge endpoint** so activity history survives; the most-complete record is kept as primary.
- **Every change is logged** — record, field, before, after, and the rule that drove it. The report doubles as a change review.
- **Idempotent:** a second run right after a fix pass finds zero remaining findings (tested).
- **Missing data is flagged, never invented.** Backfill only copies from the record's own company; anything else goes to a human/enrichment queue.
- **Normalization is mapping-table driven** ([app/normalizers.py](app/normalizers.py)) — RevOps can extend rules without touching logic.

## Observed run (committed sample)

Dry run of `app.runner` on `fixtures/crm_snapshot.json`. The people, companies, headcounts, and cities in that file are synthetic. Domains use the reserved `.example` TLD. These numbers are what the demo page shows:

| Metric | Value |
|---|---|
| Records scanned | 8 contacts, 6 companies |
| Findings | 27 |
| Field normalizations proposed | 22 (titles, phones, countries) |
| Duplicate merges detected | 3 |
| Missing critical fields flagged | 2 |
| Check | 22 + 3 + 2 = 27 |
| Second fix pass | 0 further normalizations or merges. Missing industry stays flagged, because the bot does not invent a value. |
| External writes | none unless `ENABLE_WRITES=true` |

An earlier note on this page cited 168 contacts, 168 companies, 876 findings, 341 normalizations, 147 merges, and 288 missing fields. Those parts sum to 776, not 876, and that portal export is not in the repo. The seeder's own defaults are 150 contacts and 25 company rows, so that pair is not something this repository can reproduce.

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
python -m app.runner                       # dry-run against your portal; no Slack post
ENABLE_WRITES=true python -m app.runner --apply   # apply fixes (writes a snapshot first)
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

The nightly GitHub Actions run still audits the seeded demo portal and uploads the report as an artifact (also keeps a HubSpot dev portal from expiring). It updates HubSpot or posts the Slack summary only when the repository variable `ENABLE_WRITES` is `true`. `workflow_dispatch` with `apply=true` requests a fix pass, and that pass also waits on `ENABLE_WRITES`. `python seed_messy_data.py` is a separate operator command that does create records; the web demo never calls it.

The web dashboard (`python -m app.main`) has two live paths. **Use your own keys** takes a company domain (bare host, `www.` host, or full URL) and reads that public homepage. It does not use `HUBSPOT_TOKEN` or `SLACK_WEBHOOK_URL`, and it does not call a model. Those runs are capped at 20 per IP per hour and 200 per day (`DEMO_BYOK_RATE_PER_HOUR`, `DEMO_BYOK_DAILY_CAP`). **Demo access key** uses this server's HubSpot token and is capped at 5 per IP per hour and 40 per day. Upstash Redis is used when `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` are set; otherwise each instance counts in memory. The homepage read stops at 1 MB. `/docs`, `/redoc`, and `/openapi.json` stay off unless `ENABLE_API_DOCS` is set.

`fixtures/public_run.json` is a real run on 12 Dec 2026 against the public homepages of stripe.com, shopify.com, and apple.com. `fixtures/crm_snapshot.json` stays synthetic: a private CRM is not a public source.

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
