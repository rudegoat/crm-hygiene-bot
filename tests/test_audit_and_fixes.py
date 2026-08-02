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
    assert dupes[0].label == "BRIGHTLOOP, Inc"


def test_backfill_pulls_country_from_company():
    crm = _crm()
    findings = backfill_candidates(crm.list_contacts(), crm.list_companies())
    assert any(f.record_id == "c5" and f.proposed == "Netherlands" for f in findings)


def test_dry_run_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    crm = _crm()
    result = run(dry_run=True, crm=crm)
    assert result["findings"] > 0
    assert crm.updates == [] and crm.merged == []
    assert not (tmp_path / "log.jsonl").exists()


def test_fix_pass_merges_keeps_most_complete_and_logs(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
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
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    crm = _crm()
    original_title = crm.contacts["c3"]["jobtitle"]      # "Sr. mktg mgr"

    result = run(dry_run=False, crm=crm)
    assert crm.contacts["c3"]["jobtitle"] != original_title   # normalized

    restored = rollback(crm, result["snapshot"])
    assert restored > 0
    assert crm.contacts["c3"]["jobtitle"] == original_title   # put back


def test_fixes_are_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "MOCK", True)
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", tmp_path / "log.jsonl")
    crm = _crm()
    run(dry_run=False, crm=crm)
    second = run(dry_run=False, crm=crm)
    assert second["merged"] == 0 and second["normalized"] == 0  # nothing left to fix
