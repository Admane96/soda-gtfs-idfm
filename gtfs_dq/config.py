"""Paths and constants shared by the whole project."""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = ROOT / "contracts"
REFERENCE_DIR = ROOT / "data" / "reference"
WORK_DIR = Path(os.environ.get("GTFS_WORK_DIR", ROOT / "work"))
REPORTS_DIR = ROOT / "reports"
TEMPLATES_DIR = ROOT / "templates"

# Reference extract committed to the repository (built by gtfs_dq.subset).
REFERENCE_ZIP = REFERENCE_DIR / "idfm_gtfs_metro_rer_20261201.zip"
REFERENCE_SHA256_FILE = REFERENCE_DIR / "SHA256SUMS"

# Window of service days kept in the reference extract.
REFERENCE_FIRST_DAY = "2026-12-01"
REFERENCE_LAST_DAY = "2026-12-03"

# Live feed sources, tried in this order (see gtfs_dq/extract.py).
# 1. Opendatasoft FTP mirror of IDFM, listed on transport.data.gouv.fr (resource 80921)
# 2. data.gouv.fr stable link to the same resource
LIVE_GTFS_URLS = [
    "https://eu.ftp.opendatasoft.com/stif/GTFS/IDFM-gtfs.zip",
    "https://www.data.gouv.fr/api/1/datasets/r/413988ed-d340-467b-8be2-7b999fcd207a",
]

# Soda data source name used in every contract ("dataset: gtfs/main/<table>").
DATA_SOURCE_NAME = "gtfs"


def duckdb_path(label: str) -> Path:
    """DuckDB file holding one loaded feed (label = reference | live | a test name)."""
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    return WORK_DIR / f"gtfs_{label}.duckdb"
