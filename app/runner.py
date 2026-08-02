"""Orchestration: audit -> (optionally) fix -> report -> Slack.

Every change lands in the audit log with before/after and the rule that
drove it. --dry-run reports without writing.
"""
import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone

import httpx

from app import config
from app.audit import Finding, audit_companies, audit_contacts, backfill_candidates
from app.hubspot import FakeHubSpot, HubSpot

log = logging.getLogger(__name__)


def get_crm():
    return FakeHubSpot() if config.MOCK else HubSpot(config.HUBSPOT_TOKEN)


def _log_change(entry: dict) -> None:
    config.AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(config.AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **entry}) + "\n")


def apply_fixes(crm, findings: list[Finding], dry_run: bool) -> dict:
    counts = {"normalized": 0, "merged": 0, "skipped_missing": 0}
    # records being merged away must not receive normalize/backfill writes
    merged_away = {f.record_id for f in findings if f.kind == "duplicate"}
    for f in findings:
        if f.kind == "normalize" and f.record_id in merged_away:
            continue
        if f.kind == "normalize" and f.proposed:
            if not dry_run:
                crm.update(f.object_type, f.record_id, {f.field: f.proposed})
                _log_change({"action": "normalize", **asdict(f)})
            counts["normalized"] += 1
        elif f.kind == "duplicate":
            if not dry_run:
                crm.merge(f.object_type, f.merge_into, f.record_id)
                _log_change({"action": "merge", **asdict(f)})
            counts["merged"] += 1
        elif f.kind == "missing":
            counts["skipped_missing"] += 1  # reported, not auto-invented
    return counts


def build_report(contacts_n: int, companies_n: int,
                 findings: list[Finding], counts: dict, dry_run: bool) -> str:
    mode = "DRY RUN — no changes written" if dry_run else "changes applied"
    by_kind: dict[str, list[Finding]] = {}
    for f in findings:
        by_kind.setdefault(f.kind, []).append(f)

    lines = [
        "# CRM hygiene report",
        f"_{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · {mode}_",
        "",
        f"**Scanned:** {contacts_n} contacts, {companies_n} companies",
        f"**Findings:** {len(findings)} total — "
        f"{counts['normalized']} normalizations, {counts['merged']} duplicate merges, "
        f"{counts['skipped_missing']} missing critical fields (flagged for review)",
        "",
    ]
    if by_kind.get("normalize"):
        lines += ["## Normalizations", "", "| Record | Field | Before | After | Rule |", "|---|---|---|---|---|"]
        for f in by_kind["normalize"][:50]:
            lines.append(f"| {f.label} | {f.field} | {f.current or '—'} | {f.proposed} | {f.rule} |")
        lines.append("")
    if by_kind.get("duplicate"):
        lines += ["## Duplicate merges", "", "| Duplicate | Merged into |", "|---|---|"]
        for f in by_kind["duplicate"][:50]:
            lines.append(f"| {f.label} | {f.details.get('primary', f.merge_into)} |")
        lines.append("")
    if by_kind.get("missing"):
        lines += ["## Missing critical fields (needs a human or enrichment)", ""]
        summary: dict[str, int] = {}
        for f in by_kind["missing"]:
            summary[f"{f.object_type}.{f.field}"] = summary.get(f"{f.object_type}.{f.field}", 0) + 1
        lines += [f"- `{k}`: {v} records" for k, v in sorted(summary.items())]
        lines.append("")
    return "\n".join(lines)


def send_slack_summary(findings: list[Finding], counts: dict, dry_run: bool) -> None:
    text = (f"🧹 CRM hygiene {'dry-run' if dry_run else 'run'}: "
            f"{counts['normalized']} fields normalized, {counts['merged']} dupes merged, "
            f"{counts['skipped_missing']} missing-field flags")
    if config.MOCK or not config.SLACK_WEBHOOK_URL:
        log.info("mock slack: %s", text)
        return
    httpx.post(config.SLACK_WEBHOOK_URL, json={"text": text},
               timeout=config.HTTP_TIMEOUT).raise_for_status()


def run(dry_run: bool = True, limit: int | None = None, crm=None) -> dict:
    crm = crm or get_crm()
    contacts = crm.list_contacts(limit=limit)
    companies = crm.list_companies(limit=limit)

    findings = (audit_contacts(contacts) + audit_companies(companies)
                + backfill_candidates(contacts, companies))
    counts = apply_fixes(crm, findings, dry_run)
    report = build_report(len(contacts), len(companies), findings, counts, dry_run)

    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    (config.STATE_DIR / "report.md").write_text(report, encoding="utf-8")
    send_slack_summary(findings, counts, dry_run)
    return {"contacts": len(contacts), "companies": len(companies),
            "findings": len(findings), **counts, "report": report}


if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="write changes (default: dry-run)")
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    result = run(dry_run=not args.apply, limit=args.limit)
    print(result["report"])
