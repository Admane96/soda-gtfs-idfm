"""Get the feed: the reference extract from the repository, or the latest
GTFS published by Ile-de-France Mobilites (live mode, used in CI).

The IDFM file id changes with every publication (3 times a day), so the live
mode first asks the dataset export (a small CSV "filename;url") for the URL of
the current file, then downloads it.
"""
from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path

import requests

from gtfs_dq import config

EXPORT_CSV_URL = (
    f"{config.IDFM_PORTAL}/api/explore/v2.1/catalog/datasets/{config.IDFM_DATASET}"
    "/exports/csv?delimiter=%3B"
)
TIMEOUT = 120


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def expected_reference_sha256() -> str:
    """Checksum recorded next to the reference zip (sha256sum format)."""
    for line in config.REFERENCE_SHA256_FILE.read_text().splitlines():
        digest, _, name = line.partition("  ")
        if name.strip() == config.REFERENCE_ZIP.name:
            return digest.strip()
    raise LookupError(f"{config.REFERENCE_ZIP.name} not listed in {config.REFERENCE_SHA256_FILE}")


def reference_zip() -> Path:
    """Return the committed extract after checking it was not modified."""
    actual = sha256(config.REFERENCE_ZIP)
    if actual != expected_reference_sha256():
        raise ValueError(f"reference extract changed: sha256 {actual}")
    return config.REFERENCE_ZIP


def parse_export_csv(text: str) -> str:
    """Return the GTFS URL from the dataset export ('filename;url')."""
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿")), delimiter=";"))
    for row in rows:
        if "gtfs" in (row.get("filename") or "").lower() and row.get("url", "").startswith("http"):
            return row["url"]
    raise LookupError(f"no GTFS URL in the dataset export ({len(rows)} rows)")


def latest_gtfs_url(session: requests.Session | None = None) -> str:
    s = session or requests.Session()
    resp = s.get(EXPORT_CSV_URL, timeout=TIMEOUT)
    resp.raise_for_status()
    return parse_export_csv(resp.content.decode("utf-8-sig"))


def download_latest(dest: Path) -> tuple[Path, str]:
    """Download the current full GTFS to ``dest`` and return (path, url)."""
    url = latest_gtfs_url()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=TIMEOUT) as resp:
        resp.raise_for_status()
        with dest.open("wb") as f:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    return dest, url
