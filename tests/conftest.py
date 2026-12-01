"""Shared fixtures: the reference feed is loaded and verified once per session."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from gtfs_dq import config, extract, load, soda_run

REFERENCE_CHECK_DATE = config.REFERENCE_FIRST_DAY


@pytest.fixture(scope="session")
def reference_feed(tmp_path_factory) -> Path:
    """Reference extract unzipped (directory of .txt files)."""
    dest = tmp_path_factory.mktemp("feed")
    load.extract_zip(extract.reference_zip(), dest)
    return dest


@pytest.fixture(scope="session")
def reference_db(reference_feed, tmp_path_factory) -> Path:
    db = tmp_path_factory.mktemp("db") / "reference.duckdb"
    load.load_feed(reference_feed, db)
    return db


@pytest.fixture(scope="session")
def reference_results(reference_db):
    rows, errors = soda_run.verify(reference_db, REFERENCE_CHECK_DATE)
    return rows, errors


@pytest.fixture
def mutable_db(reference_db, tmp_path) -> Path:
    """A private copy of the reference database that a test may damage."""
    target = tmp_path / "mutated.duckdb"
    shutil.copy(reference_db, target)
    return target
