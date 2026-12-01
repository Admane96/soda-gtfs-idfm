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
import zipfile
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
    """Return the GTFS URL from the dataset export ('filename;url').

    Tolerant on purpose: header case, separator (';' or ',') and BOM may vary."""
    text = text.lstrip("\ufeff")
    delimiter = ";" if text.count(";") >= text.count(",") else ","
    rows = list(csv.DictReader(io.StringIO(text), delimiter=delimiter))
    for row in rows:
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        url = row.get("url", "")
        if url.startswith("http") and ("gtfs" in row.get("filename", "").lower() or "/files/" in url):
            return url
    raise LookupError(f"no GTFS URL in the dataset export ({len(rows)} rows): {text[:200]!r}")


def find_file_url(obj) -> str | None:
    """First '.../files/<id>' URL found anywhere in a JSON answer of the portal."""
    if isinstance(obj, str):
        return obj if obj.startswith("http") and "/files/" in obj else None
    items = obj.values() if isinstance(obj, dict) else obj if isinstance(obj, list) else []
    for item in items:
        found = find_file_url(item)
        if found:
            return found
    return None


def latest_gtfs_url(session: requests.Session | None = None) -> str:
    """URL of the current GTFS file. Tries, in order:
    1. the CSV export of the dataset (what the portal's "Export" button returns);
    2. the JSON records API (same data, other format);
    3. the last URL known to work (config.LAST_KNOWN_GTFS_URL), with a warning.
    """
    s = session or requests.Session()
    attempts: list[str] = []
    try:
        resp = s.get(EXPORT_CSV_URL, timeout=TIMEOUT)
        resp.raise_for_status()
        return parse_export_csv(resp.content.decode("utf-8-sig"))
    except (requests.RequestException, LookupError) as exc:
        attempts.append(f"CSV export: {exc}")
    try:
        resp = s.get(config.IDFM_DATASET_RECORDS, timeout=TIMEOUT)
        resp.raise_for_status()
        url = find_file_url(resp.json())
        if url:
            return url
        attempts.append(f"records API: no file URL in {resp.text[:200]!r}")
    except (requests.RequestException, ValueError) as exc:
        attempts.append(f"records API: {exc}")
    for line in attempts:
        print(f"[warning] {line}")
    print(f"[warning] falling back to the last known GTFS URL: {config.LAST_KNOWN_GTFS_URL}")
    return config.LAST_KNOWN_GTFS_URL


def download_latest(dest: Path) -> tuple[Path, str]:
    """Download the current full GTFS to ``dest`` and return (path, url)."""
    url = latest_gtfs_url()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=TIMEOUT) as resp:
        resp.raise_for_status()
        with dest.open("wb") as f:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    if not zipfile.is_zipfile(dest):
        raise ValueError(f"{url} did not return a zip file: {dest.read_bytes()[:200]!r}")
    return dest, url
