"""Orchestration: audit -> (optionally) fix -> report -> Slack.

Every applied change lands in the audit log with before/after and the rule
that drove it. HubSpot updates and Slack posts run only when ENABLE_WRITES
is set. A dry run, and an apply with the flag off, still audit and report.
They list `would write:` lines and do not call HubSpot or Slack.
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

ROW_CAP = 200
WOULD_CAP = 80
_KIND_ORDER = {"normalize": 0, "duplicate": 1, "missing": 2}


def get_crm():
    return FakeHubSpot() if config.MOCK else HubSpot(config.HUBSPOT_TOKEN)


def _log_change(entry: dict) -> None:
    config.AUDIT_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(config.AUDIT_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": datetime.now(timezone.utc).isoformat(), **entry}) + "\n")


def actionable(findings: list[Finding]) -> list[Finding]:
    """Drop findings a fix pass would not act on.

    A duplicate that is about to be merged away should not also be normalized
    or flagged as missing: the surviving record is the one that matters.
    A missing field that already has a proposed value (a company-country
    backfill) is not still waiting on a person, so it is not counted twice.
    """
    merged_away = {(f.object_type, f.record_id) for f in findings if f.kind == "duplicate"}
    covered = {
        (f.object_type, f.record_id, f.field)
        for f in findings
        if f.kind == "normalize" and f.proposed and (f.object_type, f.record_id) not in merged_away
    }
    kept = []
    for finding in findings:
        if finding.kind != "duplicate" and (finding.object_type, finding.record_id) in merged_away:
            continue
        if finding.kind == "missing" and (finding.object_type, finding.record_id, finding.field) in covered:
            continue
        kept.append(finding)
    return kept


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
    field value we overwrote can be put back. Restores are external writes,
    so they wait on ENABLE_WRITES like every other HubSpot update.
    """
    payload = json.loads(Path(snapshot_path).read_text(encoding="utf-8"))
    if not config.ENABLE_WRITES:
        log.info("would write: restore %d records from %s", len(payload["records"]), snapshot_path)
        print(f"would write: restore {len(payload['records'])} records from {snapshot_path} "
              "(ENABLE_WRITES is off)")
        return 0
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


def apply_fixes(crm, findings: list[Finding], write: bool) -> tuple[dict, list[str]]:
    counts = {"normalized": 0, "merged": 0, "skipped_missing": 0}
    pending: list[str] = []
    for finding in findings:
        if finding.kind == "normalize" and finding.proposed:
            line = (f"hubspot update {finding.object_type}/{finding.record_id} "
                    f"{finding.field}: {finding.current or '—'} -> {finding.proposed}")
            if write:
                crm.update(finding.object_type, finding.record_id, {finding.field: finding.proposed})
                _log_change({"action": "normalize", **asdict(finding)})
            else:
                pending.append(line)
            counts["normalized"] += 1
        elif finding.kind == "duplicate":
            line = (f"hubspot merge {finding.object_type} {finding.record_id} "
                    f"into {finding.merge_into}")
            if write:
                crm.merge(finding.object_type, finding.merge_into, finding.record_id)
                _log_change({"action": "merge", **asdict(finding)})
            else:
                pending.append(line)
            counts["merged"] += 1
        elif finding.kind == "missing":
            counts["skipped_missing"] += 1  # reported, not auto-invented
    return counts, pending


def rows_from(findings: list[Finding]) -> list[dict]:
    rows = []
    for finding in findings:
        if finding.kind == "duplicate":
            status, field, before, after, rule = (
                "Merge", "duplicate", finding.label,
                finding.details.get("primary") or finding.merge_into, "merge",
            )
        elif finding.kind == "missing":
            status, field, before, after, rule = (
                "Missing", finding.field, finding.current or "", "", "needs a person",
            )
        else:
            status, field, before, after, rule = (
                "Normalize", finding.field, finding.current or "", finding.proposed, finding.rule,
            )
        rows.append({
            "kind": finding.kind,
            "status": status,
            "record": finding.label,
            "record_id": finding.record_id,
            "field": field,
            "before": before,
            "after": after,
            "rule": rule,
        })
    rows.sort(key=lambda row: (_KIND_ORDER.get(row["kind"], 9), row["record"], row["field"], row["record_id"]))
    return rows


def slack_text(counts: dict, dry_run: bool) -> str:
    mode = "dry-run" if dry_run else "run"
    return (f"CRM hygiene {mode}: "
            f"{counts['normalized']} fields normalized, {counts['merged']} dupes merged, "
            f"{counts['skipped_missing']} missing-field flags")


def build_report(contacts_n: int, companies_n: int, findings: list[Finding],
                 counts: dict, dry_run: bool) -> str:
    if not config.ENABLE_WRITES:
        mode = "WRITES OFF — no HubSpot updates and no Slack post"
    elif dry_run:
        mode = "DRY RUN — no CRM changes written"
    else:
        mode = "changes applied"
    by_kind: dict[str, list[Finding]] = {}
    for finding in findings:
        by_kind.setdefault(finding.kind, []).append(finding)

    accounted = counts["normalized"] + counts["merged"] + counts["skipped_missing"]
    lines = [
        "# CRM hygiene report",
        f"_{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · {mode}_",
        "",
        f"**Scanned:** {contacts_n} contacts, {companies_n} companies",
        f"**Findings:** {len(findings)}",
        (f"**Breakdown:** {counts['normalized']} normalizations + "
         f"{counts['merged']} duplicate merges + "
         f"{counts['skipped_missing']} missing critical fields = {accounted} findings"),
        "",
    ]
    if accounted != len(findings):
        lines.append(f"**Unaccounted findings:** {len(findings) - accounted}")
        lines.append("")
    if by_kind.get("normalize"):
        lines += ["## Normalizations", "", "| Record | Field | Before | After | Rule |", "|---|---|---|---|---|"]
        for finding in by_kind["normalize"][:50]:
            lines.append(f"| {finding.label} | {finding.field} | {finding.current or '—'} | "
                         f"{finding.proposed} | {finding.rule} |")
        if len(by_kind["normalize"]) > 50:
            lines.append(f"\n_{len(by_kind['normalize']) - 50} more normalizations not shown._")
        lines.append("")
    if by_kind.get("duplicate"):
        lines += ["## Duplicate merges", "", "| Duplicate | Merged into |", "|---|---|"]
        for finding in by_kind["duplicate"][:50]:
            lines.append(f"| {finding.label} | {finding.details.get('primary', finding.merge_into)} |")
        lines.append("")
    if by_kind.get("missing"):
        lines += ["## Missing critical fields (needs a human or enrichment)", ""]
        summary: dict[str, int] = {}
        for finding in by_kind["missing"]:
            key = f"{finding.object_type}.{finding.field}"
            summary[key] = summary.get(key, 0) + 1
        lines += [f"- `{key}`: {count} records" for key, count in sorted(summary.items())]
        lines.append("")
    return "\n".join(lines)


def writes_section(pending: list[str], slack_posted: bool, writes_applied: bool) -> str:
    shown = pending[:WOULD_CAP]
    lines = ["## External writes", ""]
    if not config.ENABLE_WRITES:
        lines.append("ENABLE_WRITES is off. No HubSpot updates and no Slack post were sent.")
    else:
        if writes_applied:
            lines.append("HubSpot updates were applied.")
        else:
            lines.append("No HubSpot updates were applied.")
        if slack_posted:
            lines.append("Slack summary was posted.")
        else:
            lines.append("No Slack post was sent.")
    if shown:
        lines += ["", "Would write:"]
        lines += [f"- would write: {item}" for item in shown]
        if len(pending) > len(shown):
            lines.append(f"- would write: {len(pending) - len(shown)} more proposed writes not shown")
    lines.append("")
    return "\n".join(lines)


def send_slack(counts: dict, dry_run: bool) -> bool:
    """Post only when writes are enabled and a real webhook is configured."""
    text = slack_text(counts, dry_run)
    if not config.ENABLE_WRITES or config.MOCK or not config.SLACK_WEBHOOK_URL:
        log.info("would write: slack: %s", text)
        return False
    httpx.post(config.SLACK_WEBHOOK_URL, json={"text": text},
               timeout=config.HTTP_TIMEOUT).raise_for_status()
    return True


def _on_domain(records: list[dict], domain: str | None, kind: str) -> list[dict]:
    """Keep records whose company domain or email host is exactly `domain`."""
    if not domain:
        return records
    host = domain.lower().removeprefix("www.")
    kept = []
    for row in records:
        if kind == "companies":
            value = (row.get("domain") or "").lower().removeprefix("www.")
            if value == host:
                kept.append(row)
        else:
            email = (row.get("email") or "").lower()
            if email.endswith("@" + host):
                kept.append(row)
    return kept


def run(dry_run: bool = True, limit: int | None = None, crm=None,
        domain: str | None = None) -> dict:
    crm = crm or get_crm()
    contacts = _on_domain(crm.list_contacts(limit=limit), domain, "contacts")
    companies = _on_domain(crm.list_companies(limit=limit), domain, "companies")

    findings = actionable(
        audit_contacts(contacts) + audit_companies(companies)
        + backfill_candidates(contacts, companies)
    )

    writes_applied = (not dry_run) and config.ENABLE_WRITES
    snapshot = ""
    if writes_applied and findings:
        snapshot = write_snapshot(crm, findings)   # no backup, no writes

    counts, pending = apply_fixes(crm, findings, write=writes_applied)
    slack_posted = send_slack(counts, dry_run)
    if not slack_posted:
        pending = [f"slack: {slack_text(counts, dry_run)}", *pending]

    report = build_report(len(contacts), len(companies), findings, counts, dry_run)
    if snapshot:
        report += f"\n_Pre-write snapshot: `{snapshot}` — restore with `--rollback`._\n"
    report += "\n" + writes_section(pending, slack_posted, writes_applied)

    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    (config.STATE_DIR / "report.md").write_text(report, encoding="utf-8")

    rows = rows_from(findings)
    would = [f"would write: {item}" for item in pending[:WOULD_CAP]]
    if len(pending) > WOULD_CAP:
        would.append(f"would write: {len(pending) - WOULD_CAP} more proposed writes not shown")
    return {
        "contacts": len(contacts),
        "companies": len(companies),
        "findings": len(findings),
        **counts,
        "dry_run": dry_run,
        "writes_enabled": bool(config.ENABLE_WRITES),
        "writes_applied": writes_applied,
        "slack_posted": slack_posted,
        "would_write": would,
        "would_write_total": len(pending),
        "rows": rows[:ROW_CAP],
        "rows_total": len(rows),
        "report": report,
        "snapshot": snapshot,
        "domain": domain or "",
        "note": (f"No CRM records in this portal use {domain}."
                 if domain and not contacts and not companies else ""),
    }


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
        restored = rollback(get_crm(), args.rollback)
        if config.ENABLE_WRITES:
            print(f"restored {restored} records")
    else:
        result = run(dry_run=not args.apply, limit=args.limit)
        print(result["report"])
