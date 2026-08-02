"""Orchestration: audit -> (optionally) fix -> report -> Slack.

Every change lands in the audit log with before/after and the rule that
drove it. --dry-run reports without writing.
"""
import json
import logging
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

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


def write_snapshot(crm, findings: list[Finding]) -> str:
    """Back up every record we're about to touch, before touching it.

    HubSpot merges are irreversible. A hygiene bot without a pre-write
    snapshot is a bot that can silently destroy a book of business, so a
    fix pass refuses to run until this succeeds.
    """
    touched = {(f.object_type, f.record_id) for f in findings
               if f.kind in ("normalize", "duplicate")}
    touched |= {(f.object_type, f.merge_into) for f in findings if f.merge_into}
    by_type = {"contacts": {r["id"]: r for r in crm.list_contacts()},
               "companies": {r["id"]: r for r in crm.list_companies()}}
    payload = {"ts": datetime.now(timezone.utc).isoformat(),
               "records": [by_type[t][rid] for t, rid in touched
                           if rid in by_type.get(t, {})]}
    snap_dir = config.STATE_DIR / "snapshots"
    snap_dir.mkdir(parents=True, exist_ok=True)
    path = snap_dir / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    log.info("snapshot written: %s (%d records)", path, len(payload["records"]))
    return str(path)


def rollback(crm, snapshot_path: str) -> int:
    """Restore field values from a snapshot.

    Merges cannot be un-merged -- the deleted record id is gone -- but every
    field value we overwrote can be put back, which is the damage that
    actually matters in practice.
    """
    payload = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    restored = 0
    for record in payload["records"]:
        object_type = "contacts" if "email" in record else "companies"
        props = {k: v for k, v in record.items() if k != "id"}
        try:
            crm.update(object_type, record["id"], props)
            restored += 1
        except Exception as exc:  # noqa: BLE001 -- a merged-away id is expected to fail
            log.warning("could not restore %s: %s", record["id"], exc)
    return restored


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

    snapshot = ""
    if not dry_run and findings:
        snapshot = write_snapshot(crm, findings)   # no backup, no writes

    counts = apply_fixes(crm, findings, dry_run)
    report = build_report(len(contacts), len(companies), findings, counts, dry_run)
    if snapshot:
        report += f"\n_Pre-write snapshot: `{snapshot}` — restore with `--rollback`._\n"

    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    (config.STATE_DIR / "report.md").write_text(report, encoding="utf-8")
    send_slack_summary(findings, counts, dry_run)
    return {"contacts": len(contacts), "companies": len(companies),
            "findings": len(findings), **counts, "report": report,
            "snapshot": snapshot}


if __name__ == "__main__":
    import argparse
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="write changes (default: dry-run)")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--rollback", metavar="SNAPSHOT",
                        help="restore field values from a snapshot file")
    args = parser.parse_args()
    if args.rollback:
        print(f"restored {rollback(get_crm(), args.rollback)} records")
    else:
        result = run(dry_run=not args.apply, limit=args.limit)
        print(result["report"])
