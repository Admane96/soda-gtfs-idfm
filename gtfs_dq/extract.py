"""Get the feed: the reference extract from the repository, or the latest
GTFS published by Ile-de-France Mobilites (live mode, used in CI).

Where the live feed comes from: the IDFM portal API answers 403 Forbidden to
anonymous clients (CI has no account there). The same file is published openly
on the Opendatasoft FTP mirror listed by transport.data.gouv.fr, the French
national access point for transport data (resource 80921). The mirror is tried
first, then the data.gouv.fr stable link to the same resource.
"""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import requests

from gtfs_dq import config

TIMEOUT = 300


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


def _download(url: str, dest: Path, session) -> None:
    with session.get(url, stream=True, timeout=TIMEOUT, allow_redirects=True) as resp:
        resp.raise_for_status()
        with dest.open("wb") as f:
            for chunk in resp.iter_content(chunk_size=1 << 20):
                f.write(chunk)
    if not zipfile.is_zipfile(dest):
        raise ValueError(f"not a zip file: {dest.read_bytes()[:120]!r}")
    with zipfile.ZipFile(dest) as zf:
        if "stop_times.txt" not in zf.namelist():
            raise ValueError("zip without stop_times.txt: not a GTFS feed")


def download_latest(dest: Path, urls: list[str] | None = None, session=None) -> tuple[Path, str]:
    """Download the current full GTFS to ``dest`` from the first source that works."""
    s = session or requests.Session()
    dest.parent.mkdir(parents=True, exist_ok=True)
    errors = []
    for url in urls or config.LIVE_GTFS_URLS:
        try:
            _download(url, dest, s)
            return dest, url
        except (requests.RequestException, ValueError) as exc:
            print(f"[warning] {url}: {exc}")
            errors.append(f"{url}: {exc}")
    raise RuntimeError("no GTFS source answered with a valid feed:\n" + "\n".join(errors))
