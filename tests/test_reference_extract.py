"""File-level checks on the committed reference extract (before any SQL).

These are the checks a GTFS consumer does when it receives a zip: is it the
file we expect, are the mandatory files there, can every file be read as
UTF-8 CSV with a consistent number of fields?
"""
from __future__ import annotations

import csv
import zipfile

import pytest

from gtfs_dq import config, extract, spec

PRESENT = ["agency", "routes", "trips", "stop_times", "stops", "calendar", "calendar_dates",
           "transfers", "pathways", "shapes"]


def test_reference_zip_checksum_matches():
    assert extract.sha256(config.REFERENCE_ZIP) == extract.expected_reference_sha256()


def test_reference_zip_fits_github_web_upload_limit():
    assert config.REFERENCE_ZIP.stat().st_size < 25 * 1024 * 1024


def test_files_are_at_the_root_of_the_archive():
    with zipfile.ZipFile(config.REFERENCE_ZIP) as zf:
        assert all("/" not in n for n in zf.namelist())


@pytest.mark.parametrize("table", [t for t, f in spec.FILES.items() if f.required])
def test_required_file_present(reference_feed, table):
    assert (reference_feed / spec.FILES[table].name).exists()


def test_calendar_or_calendar_dates_present(reference_feed):
    assert (reference_feed / "calendar.txt").exists() or (reference_feed / "calendar_dates.txt").exists()


@pytest.mark.parametrize("table", PRESENT)
def test_file_is_utf8_without_bom(reference_feed, table):
    raw = (reference_feed / f"{table}.txt").read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    raw.decode("utf-8")  # raises if not UTF-8


@pytest.mark.parametrize("table", PRESENT)
def test_header_has_required_columns(reference_feed, table):
    with (reference_feed / f"{table}.txt").open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    missing = set(spec.FILES[table].required_columns) - set(header)
    assert not missing, f"{table}.txt lacks {missing}"


@pytest.mark.parametrize("table", PRESENT)
def test_header_columns_are_unique_and_trimmed(reference_feed, table):
    with (reference_feed / f"{table}.txt").open(encoding="utf-8", newline="") as f:
        header = next(csv.reader(f))
    assert len(header) == len(set(header))
    assert all(h == h.strip() and h for h in header)


@pytest.mark.parametrize("table", PRESENT)
def test_every_row_has_as_many_fields_as_the_header(reference_feed, table):
    with (reference_feed / f"{table}.txt").open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        width = len(next(reader))
        bad = [i for i, row in enumerate(reader, start=2) if len(row) != width]
    assert not bad, f"{len(bad)} ragged rows, first at line {bad[0]}"


def test_extract_keeps_16_metro_and_5_rer_lines(reference_feed):
    with (reference_feed / "routes.txt").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    metro = sorted(r["route_short_name"] for r in rows if r["route_type"] == "1")
    rer = sorted(r["route_short_name"] for r in rows if r["route_type"] == "2")
    assert len(metro) == 16 and {"1", "3B", "7B", "14"} <= set(metro)
    assert rer == ["A", "B", "C", "D", "E"]


def test_feed_info_absence_is_reported():
    """feed_info.txt is only recommended; IDFM does not publish it (documented finding)."""
    with zipfile.ZipFile(config.REFERENCE_ZIP) as zf:
        assert "feed_info.txt" not in zf.namelist()
