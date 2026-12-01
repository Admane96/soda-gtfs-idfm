"""The run command and the HTML report."""
from __future__ import annotations

import json

from gtfs_dq import config, report, run


def test_reference_run_writes_results_and_succeeds(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(config, "WORK_DIR", tmp_path / "work")
    assert run.main(["reference"]) == 0
    data = json.loads((tmp_path / "reports" / "reference_results.json").read_text(encoding="utf-8"))
    assert data["summary"]["failed"] == 0
    assert data["summary"]["checks"] == len(data["checks"]) > 100
    assert data["profile"]["rows"]["routes"] == 21
    lines = {line["name"]: line for line in data["profile"]["lines"]}
    assert lines["14"]["trips"] > 0 and lines["A"]["first"] is not None

    out = report.write_report(tmp_path / "site")
    html = out.read_text(encoding="utf-8")
    assert "Reference extract" in html
    assert "ST19" in html                      # documented warning appears in the findings
    assert "Latest live feed" not in html      # no live results in this test


def test_report_by_dimension_counts_every_check():
    checks = [
        {"dimension": "validity", "outcome": "passed"},
        {"dimension": "validity", "outcome": "warn"},
        {"dimension": "timeliness", "outcome": "failed"},
    ]
    table = {d["dimension"]: d for d in report.by_dimension(checks)}
    assert table["validity"]["total"] == 2 and table["validity"]["warn"] == 1
    assert table["timeliness"]["failed"] == 1
    assert list(table) == ["validity", "timeliness"]     # fixed dimension order
