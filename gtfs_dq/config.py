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

# IDFM open data portal (Opendatasoft). The file id of the GTFS changes with
# every publication, so the live mode looks it up through the dataset API.
IDFM_DATASET = "offre-horaires-tc-gtfs-idfm"
IDFM_PORTAL = "https://data.iledefrance-mobilites.fr"
IDFM_DATASET_RECORDS = (
    f"{IDFM_PORTAL}/api/explore/v2.1/catalog/datasets/{IDFM_DATASET}/records?limit=20"
)

# URL given by the portal's export on 2026-12-01: used only if both lookups fail.
LAST_KNOWN_GTFS_URL = (
    f"{IDFM_PORTAL}/api/explore/v2.1/catalog/datasets/{IDFM_DATASET}/files/a925e164271e4bca93433756d6a340d1"
)

# Soda data source name used in every contract ("dataset: gtfs/main/<table>").
DATA_SOURCE_NAME = "gtfs"


def duckdb_path(label: str) -> Path:
    """DuckDB file holding one loaded feed (label = reference | live | a test name)."""
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    return WORK_DIR / f"gtfs_{label}.duckdb"
