"""Run every Soda contract against a loaded feed and collect the results."""
from __future__ import annotations

import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from gtfs_dq import config

# Soda Core sends anonymous usage traces by default; not wanted in CI.
os.environ.setdefault("SODA_CORE_TELEMETRY_ENABLED", "false")

from soda_core.contracts.api.verify_api import verify_contract_locally

DATA_SOURCE_YAML = """\
type: duckdb
name: {name}
connection:
  database: "{path}"
  read_only: true
"""


@dataclass
class CheckRow:
    contract: str          # file name without .yml, e.g. stop_times
    rule: str              # stable id from the contract attributes, e.g. ST15
    name: str
    check_type: str        # missing, invalid, duplicate, failed_rows, metric...
    column: str | None
    dimension: str
    outcome: str           # passed | warn | failed | not_evaluated
    value: float | None    # number of bad rows, or the metric value
    rows_tested: int | None
    level: str             # fail | warn (what the threshold is set to)
    line: int

    def to_dict(self) -> dict:
        return asdict(self)


def contract_files() -> list[Path]:
    return sorted(config.CONTRACTS_DIR.glob("*.yml"))


def _outcome(result) -> str:
    if result.is_passed:
        return "passed"
    if result.is_warned:
        return "warn"
    if result.is_failed:
        return "failed"
    return "not_evaluated"


def verify(db_path: Path, check_date: str, contracts: list[Path] | None = None) -> tuple[list[CheckRow], list[str]]:
    """Verify the contracts and return (one row per check, errors)."""
    rows: list[CheckRow] = []
    errors: list[str] = []
    with tempfile.NamedTemporaryFile("w", suffix=".yml", delete=False) as ds:
        ds.write(DATA_SOURCE_YAML.format(name=config.DATA_SOURCE_NAME, path=db_path.as_posix()))
        ds_path = ds.name
    try:
        for contract in contracts or contract_files():
            session = verify_contract_locally(
                data_source_file_path=ds_path,
                contract_file_path=str(contract),
                variables={"check_date": check_date},
            )
            if session.has_errors:
                errors.append(f"{contract.name}: {session.get_errors_str()}")
            for cvr in session.contract_verification_results:
                for res in cvr.check_results:
                    chk = res.check
                    attrs = chk.attributes or {}
                    diag = res.diagnostic_metric_values or {}
                    warn_level = chk.threshold is not None and str(chk.threshold.level).lower().endswith("warn")
                    rows.append(CheckRow(
                        contract=contract.stem,
                        rule=str(attrs.get("rule", "")),
                        name=chk.name or chk.type,
                        check_type=chk.type,
                        column=chk.column_name,
                        dimension=str(attrs.get("dimension", "other")),
                        outcome=_outcome(res),
                        value=res.threshold_value,
                        rows_tested=diag.get("check_rows_tested") or diag.get("dataset_rows_tested"),
                        level="warn" if warn_level else "fail",
                        line=chk.contract_file_line,
                    ))
    finally:
        os.unlink(ds_path)
    return rows, errors


def summarise(rows: list[CheckRow]) -> dict[str, int]:
    out = {"checks": len(rows), "passed": 0, "warn": 0, "failed": 0, "not_evaluated": 0}
    for r in rows:
        out[r.outcome] += 1
    return out
