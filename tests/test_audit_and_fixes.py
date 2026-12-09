import json
from pathlib import Path

from app import config
from app.audit import audit_companies, audit_contacts, backfill_candidates
from app.hubspot import FakeHubSpot
from app.runner import rollback, run


def _crm():
    return FakeHubSpot(config.FIXTURES_DIR / "crm_snapshot.json")


def test_contact_duplicates_detected_case_insensitively():
    crm = _crm()
    findings = audit_contacts(crm.list_contacts())
    dupes = [f for f in findings if f.kind == "duplicate"]
    # Omar (case-variant email) and Maya (+alt email, name+company match)
    assert len(dupes) == 2
    assert all(f.merge_into for f in dupes)


def test_company_duplicates_detected_by_fuzzy_name():
    crm = _crm()
    dupes = [f for f in audit_companies(crm.list_companies()) if f.kind == "duplicate"]
    assert len(dupes) == 1
    assert dupes[0].label == "SAMPLE HARBOR, Inc"


def test_backfill_pulls_country_from_company():
    crm = _crm()
    findings = backfill_candidates(crm.list_contacts(), crm.list_companies())
    assert any(f.record_id == "c5" and f.proposed == "Netherlands" for f in findings)


def test_dry_run_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "ENABLE_WRITES", False)
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T/B/secret")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    posts = []
    monkeypatch.setattr("app.runner.httpx.post", lambda *args, **kwargs: posts.append(args))
    crm = _crm()
    result = run(dry_run=True, crm=crm)
    assert result["findings"] > 0
    assert result["findings"] == (
        result["normalized"] + result["merged"] + result["skipped_missing"]
    )
    assert crm.updates == [] and crm.merged == []
    assert posts == []
    assert result["slack_posted"] is False
    assert result["writes_enabled"] is False
    assert any(line.startswith("would write: slack:") for line in result["would_write"])
    assert "would write:" in result["report"]
    assert not (tmp_path / "log.jsonl").exists()


def test_apply_without_enable_writes_does_not_touch_crm(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ENABLE_WRITES", False)
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T/B/secret")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    posts = []
    monkeypatch.setattr("app.runner.httpx.post", lambda *args, **kwargs: posts.append(args))
    crm = _crm()
    result = run(dry_run=False, crm=crm)
    assert crm.updates == [] and crm.merged == []
    assert posts == []
    assert result["writes_applied"] is False
    assert result["snapshot"] == ""
    assert any(line.startswith("would write: hubspot") for line in result["would_write"])
    assert "ENABLE_WRITES is off" in result["report"]


def test_apply_with_enable_writes_posts_slack_when_not_mock(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", False)
    monkeypatch.setattr(config, "ENABLE_WRITES", True)
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/T/B/secret")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    posts = []

    class Resp:
        def raise_for_status(self):
            return None

    def post(url, json=None, timeout=None):
        posts.append({"url": url, "json": json})
        return Resp()

    monkeypatch.setattr("app.runner.httpx.post", post)
    result = run(dry_run=True, crm=_crm())
    assert len(posts) == 1
    assert posts[0]["url"].endswith("/secret")
    assert "CRM hygiene dry-run" in posts[0]["json"]["text"]
    assert "🧹" not in posts[0]["json"]["text"]
    assert result["slack_posted"] is True
    assert result["writes_applied"] is False
    assert crm_was_not_written(result)


def crm_was_not_written(result):
    return all(not line.startswith("would write: slack:") for line in result["would_write"])


def test_fix_pass_merges_keeps_most_complete_and_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "ENABLE_WRITES", True)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    crm = _crm()
    before_contacts = len(crm.list_contacts())
    result = run(dry_run=False, crm=crm)

    assert result["merged"] == 3            # 2 contact dupes + 1 company dupe
    assert len(crm.list_contacts()) == before_contacts - 2
    # Maya's surviving record is the complete one (c1) and kept her phone
    maya = [c for c in crm.list_contacts() if c["firstname"] == "Maya"]
    assert len(maya) == 1 and maya[0]["id"] == "c1" and maya[0]["phone"]
    # every change was audit-logged
    log_lines = (tmp_path / "log.jsonl").read_text().splitlines()
    assert len(log_lines) == result["merged"] + result["normalized"]
    # report generated with both sections
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "Duplicate merges" in report and "Normalizations" in report


def test_fix_pass_writes_snapshot_before_touching_anything(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "ENABLE_WRITES", True)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    crm = _crm()
    maya_before = dict(crm.contacts["c1"])

    result = run(dry_run=False, crm=crm)

    snapshot = json.loads(Path(result["snapshot"]).read_text(encoding="utf-8"))
    saved = {r["id"]: r for r in snapshot["records"]}
    # the record that gets merged away is in the backup, with its original values
    assert "c2" in saved
    assert saved["c1"]["jobtitle"] == maya_before["jobtitle"]
    assert "Pre-write snapshot" in result["report"]


def test_dry_run_writes_no_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    result = run(dry_run=True, crm=_crm())
    assert result["snapshot"] == ""
    assert not (tmp_path / "snapshots").exists()


def test_rollback_restores_overwritten_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "ENABLE_WRITES", True)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    crm = _crm()
    original_title = crm.contacts["c3"]["jobtitle"]      # "Sr. mktg mgr"

    result = run(dry_run=False, crm=crm)
    assert crm.contacts["c3"]["jobtitle"] != original_title   # normalized

    restored = rollback(crm, result["snapshot"])
    assert restored > 0
    assert crm.contacts["c3"]["jobtitle"] == original_title   # put back


def test_saved_sample_matches_a_fresh_dry_run(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ENABLE_WRITES", False)
    monkeypatch.setattr(config, "SLACK_WEBHOOK_URL", "")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    fresh = run(dry_run=True, crm=_crm())
    saved = json.loads((config.FIXTURES_DIR / "sample_run.json").read_text(encoding="utf-8"))
    for key in ("contacts", "companies", "findings", "normalized", "merged",
                "skipped_missing", "rows", "would_write"):
        assert saved[key] == fresh[key]
    assert saved["findings"] == saved["normalized"] + saved["merged"] + saved["skipped_missing"]
    assert saved["sample"] is True
    assert str(saved["sample_label"]).startswith("Sample data")
    assert any(row["after"] == "Head of Business Development" for row in saved["rows"])
    raw = (config.FIXTURES_DIR / "crm_snapshot.json").read_text(encoding="utf-8")
    for banned in ("BrightLoop", "Quartzlane", "Fernworks", "Holloway", "Saffron", "Copperfield"):
        assert banned not in raw


def test_fixes_are_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "ENABLE_WRITES", True)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    crm = _crm()
    run(dry_run=False, crm=crm)
    second = run(dry_run=False, crm=crm)
    # Merges and normalizations do not come back. Missing industry is still
    # flagged, because the bot does not invent a value for it.
    assert second["merged"] == 0 and second["normalized"] == 0
    assert second["skipped_missing"] > 0
    assert second["findings"] == second["skipped_missing"]
