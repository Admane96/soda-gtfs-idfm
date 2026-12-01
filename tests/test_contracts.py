"""The Soda contracts themselves, then one test per Soda check on the reference.

Expected outcome on the reference extract: every check passes except the
three documented warnings (see docs/TEST_CASES_EXPLAINED.md, "Findings").
"""
from __future__ import annotations

import pytest
import yaml

from gtfs_dq import soda_run, spec

CONTRACTS = soda_run.contract_files()

# Real observations in the IDFM data: warnings, never blocking.
EXPECTED_WARNINGS = {
    "RO12": 2,   # RER A and B: white text on official colours, contrast < 4.5
    "ST19": 16,  # RER hops faster than 140 km/h (times rounded to the minute)
    "SP13": 4,   # Creil (RER D terminus) is outside Ile-de-France
}


def _all_checks(doc: dict):
    for check in doc.get("checks", []):
        yield from check.values()
    for col in doc.get("columns", []):
        for check in col.get("checks", []) or []:
            yield from check.values()


def test_one_contract_per_checked_gtfs_file():
    assert sorted(c.stem for c in CONTRACTS) == sorted(spec.CHECKED_TABLES)


@pytest.mark.parametrize("contract", CONTRACTS, ids=lambda p: p.stem)
def test_contract_targets_its_own_table(contract):
    doc = yaml.safe_load(contract.read_text(encoding="utf-8"))
    assert doc["dataset"] == f"gtfs/main/{contract.stem}"


@pytest.mark.parametrize("contract", CONTRACTS, ids=lambda p: p.stem)
def test_every_check_has_a_name_a_rule_and_a_dimension(contract):
    doc = yaml.safe_load(contract.read_text(encoding="utf-8"))
    for check in _all_checks(doc):
        assert check and check.get("name"), f"unnamed check in {contract.name}"
        attrs = check.get("attributes") or {}
        assert attrs.get("rule") and attrs.get("dimension"), check["name"]


def test_rule_ids_are_unique_across_contracts():
    rules = []
    for contract in CONTRACTS:
        rules += [c["attributes"]["rule"] for c in _all_checks(yaml.safe_load(contract.read_text()))]
    assert len(rules) == len(set(rules))


@pytest.mark.parametrize("contract", CONTRACTS, ids=lambda p: p.stem)
def test_contract_declares_required_columns(contract):
    doc = yaml.safe_load(contract.read_text(encoding="utf-8"))
    declared = {c["name"] for c in doc.get("columns", []) if not c.get("optional")}
    assert set(spec.FILES[contract.stem].required_columns) <= declared


def test_contracts_run_without_errors(reference_results):
    _, errors = reference_results
    assert errors == []


def test_no_blocking_failure_on_reference(reference_results):
    rows, _ = reference_results
    failed = [(r.rule, r.name, r.value) for r in rows if r.outcome in ("failed", "not_evaluated")]
    assert failed == []


def test_only_documented_warnings_on_reference(reference_results):
    rows, _ = reference_results
    assert {r.rule: r.value for r in rows if r.outcome == "warn"} == EXPECTED_WARNINGS


def _rules():
    rules = []
    for contract in CONTRACTS:
        rules += [c["attributes"]["rule"] for c in _all_checks(yaml.safe_load(contract.read_text()))]
    return sorted(rules)


@pytest.mark.parametrize("rule", _rules())
def test_soda_check_on_reference(reference_results, rule):
    rows, _ = reference_results
    [row] = [r for r in rows if r.rule == rule]
    expected = "warn" if rule in EXPECTED_WARNINGS else "passed"
    assert row.outcome == expected, f"{rule} {row.name}: {row.outcome} (value {row.value})"
