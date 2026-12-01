"""Command line entry point.

    python -m gtfs_dq.run reference            # committed extract, judged on 2026-12-01
    python -m gtfs_dq.run live                 # latest IDFM feed, judged today
    python -m gtfs_dq.run live --zip feed.zip  # a feed already downloaded
    python -m gtfs_dq.run report               # HTML report from the JSON results

Exit code 1 when a blocking check fails (threshold level "fail") or a
contract cannot be executed. Warnings never fail the run.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from gtfs_dq import config, extract, load, profile, report, soda_run


def results_path(label: str) -> Path:
    return config.REPORTS_DIR / f"{label}_results.json"


def run_feed(label: str, zip_path: Path, check_date: str, source: str) -> int:
    started = time.time()
    db_path, counts = load.load_zip(zip_path, label)
    loaded = time.time()
    rows, errors = soda_run.verify(db_path, check_date)
    summary = soda_run.summarise(rows)
    payload = {
        "label": label,
        "source": source,
        "zip": zip_path.name,
        "zip_sha256": extract.sha256(zip_path),
        "zip_mb": round(zip_path.stat().st_size / 1e6, 1),
        "check_date": check_date,
        "generated_at": datetime.now(ZoneInfo("Europe/Paris")).isoformat(timespec="seconds"),
        "load_seconds": round(loaded - started, 1),
        "check_seconds": round(time.time() - loaded, 1),
        "summary": summary,
        "errors": errors,
        "profile": profile.feed_profile(db_path, check_date),
        "checks": [r.to_dict() for r in rows],
    }
    config.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    results_path(label).write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"{label}: {counts['stop_times']:,} stop_times loaded in {payload['load_seconds']} s")
    print(f"{label}: {summary['checks']} checks -> {summary['passed']} passed, "
          f"{summary['warn']} warnings, {summary['failed']} failed ({payload['check_seconds']} s)")
    for r in rows:
        if r.outcome != "passed":
            print(f"  [{r.outcome.upper():6s}] {r.rule} {r.contract}: {r.name} -> {r.value}")
    for e in errors:
        print(f"  [ERROR] {e}", file=sys.stderr)
    return 1 if summary["failed"] or summary["not_evaluated"] or errors else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="gtfs_dq.run")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reference")
    live = sub.add_parser("live")
    live.add_argument("--zip", type=Path, help="use this feed instead of downloading it")
    live.add_argument("--check-date", help="YYYY-MM-DD (default: today in Paris)")
    sub.add_parser("report")
    args = parser.parse_args(argv)

    if args.cmd == "reference":
        return run_feed("reference", extract.reference_zip(), config.REFERENCE_FIRST_DAY,
                        "reference extract (metro + RER, 1-3 Dec 2026)")
    if args.cmd == "live":
        check_date = args.check_date or datetime.now(ZoneInfo("Europe/Paris")).date().isoformat()
        if args.zip:
            zip_path, source = args.zip, f"local file {args.zip.name}"
        else:
            zip_path, url = extract.download_latest(config.WORK_DIR / "idfm_gtfs_latest.zip")
            source = f"latest IDFM publication ({url})"
        return run_feed("live", zip_path, check_date, source)
    report.write_report()
    return 0


if __name__ == "__main__":
    sys.exit(main())
