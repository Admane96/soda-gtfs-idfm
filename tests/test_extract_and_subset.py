"""Getting the feed: live download with fallback (mocked, no network) and the subset builder."""
from __future__ import annotations

import csv
import zipfile

import pytest

from gtfs_dq import config, extract, subset


class FakeResponse:
    def __init__(self, body: bytes = b"", status: int = 200):
        self.body, self.status = body, status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def raise_for_status(self):
        if self.status >= 400:
            raise extract.requests.HTTPError(f"{self.status} Client Error")

    def iter_content(self, chunk_size):
        yield self.body


class FakeSession:
    def __init__(self, answers: dict[str, FakeResponse]):
        self.answers, self.calls = answers, []

    def get(self, url, **kwargs):
        self.calls.append(url)
        return self.answers[url]


def _gtfs_zip_bytes(tmp_path) -> bytes:
    path = tmp_path / "mini.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("stop_times.txt", "trip_id,stop_sequence\n")
    return path.read_bytes()


def test_live_sources_are_public_https_urls():
    assert config.LIVE_GTFS_URLS[0] == "https://eu.ftp.opendatasoft.com/stif/GTFS/IDFM-gtfs.zip"
    assert all(u.startswith("https://") for u in config.LIVE_GTFS_URLS)


def test_download_uses_the_first_source_that_works(tmp_path):
    session = FakeSession({"https://a/feed.zip": FakeResponse(_gtfs_zip_bytes(tmp_path))})
    path, url = extract.download_latest(tmp_path / "out.zip", ["https://a/feed.zip"], session)
    assert url == "https://a/feed.zip" and zipfile.is_zipfile(path)


def test_forbidden_source_falls_back_to_the_next_one(tmp_path, capsys):
    """First CI runs: the IDFM portal API answered 403 Forbidden."""
    session = FakeSession({
        "https://portal/files/x": FakeResponse(status=403),
        "https://mirror/IDFM-gtfs.zip": FakeResponse(_gtfs_zip_bytes(tmp_path)),
    })
    _, url = extract.download_latest(tmp_path / "out.zip", list(session.answers), session)
    assert url == "https://mirror/IDFM-gtfs.zip"
    assert "403" in capsys.readouterr().out


def test_html_page_instead_of_a_zip_is_rejected(tmp_path):
    session = FakeSession({"https://login/page": FakeResponse(b"<html>Please sign in</html>")})
    with pytest.raises(RuntimeError, match="not a zip file"):
        extract.download_latest(tmp_path / "out.zip", ["https://login/page"], session)


def test_zip_that_is_not_a_gtfs_is_rejected(tmp_path):
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as zf:
        zf.writestr("readme.txt", "hello")
    session = FakeSession({"https://x/other.zip": FakeResponse(other.read_bytes())})
    with pytest.raises(RuntimeError, match="not a GTFS feed"):
        extract.download_latest(tmp_path / "out.zip", ["https://x/other.zip"], session)


def test_a_modified_reference_zip_is_refused(monkeypatch):
    monkeypatch.setattr(extract, "expected_reference_sha256", lambda: "0" * 64)
    with pytest.raises(ValueError, match="reference extract changed"):
        extract.reference_zip()


def _count_rows(path):
    with path.open(encoding="utf-8", newline="") as f:
        return sum(1 for _ in csv.reader(f)) - 1


def test_subset_of_the_reference_is_the_reference(reference_feed, tmp_path):
    """The extract is closed (rebuilding it from itself keeps every row) and
    reproducible (every rebuilt file is byte-for-byte the committed one).

    The files are compared after decompression, not the zip itself: the
    compressed bytes depend on the zlib build of the machine (zlib vs zlib-ng)."""
    out = tmp_path / "again.zip"
    counts = subset.build_subset(reference_feed, out)
    for table, n in counts.items():
        assert n == _count_rows(reference_feed / f"{table}.txt"), table
    with zipfile.ZipFile(out) as rebuilt, zipfile.ZipFile(config.REFERENCE_ZIP) as committed:
        assert sorted(rebuilt.namelist()) == sorted(committed.namelist())
        for name in committed.namelist():
            assert rebuilt.read(name) == committed.read(name), name


def test_subset_keeps_only_metro_rer_and_the_service_window(tmp_path):
    files = {
        "agency.txt": "agency_id,agency_name,agency_url,agency_timezone\n"
                      "IDFM:Operator_100,RATP,https://x.fr,Europe/Paris\nIDFM:71,RER,https://x.fr,Europe/Paris\n"
                      "IDFM:1046,Transilien,https://x.fr,Europe/Paris\n",
        "routes.txt": "route_id,agency_id,route_short_name,route_type\n"
                      "M1,IDFM:Operator_100,1,1\nRA,IDFM:71,A,2\nRH,IDFM:1046,H,2\nB1,IDFM:Operator_100,38,3\n",
        "trips.txt": "route_id,service_id,trip_id,shape_id\n"
                     "M1,WEEK,t_m1,sh1\nM1,JAN,t_m1_jan,sh1\nRA,WEEK,t_ra,sh2\nRH,WEEK,t_rh,sh3\nB1,WEEK,t_b1,sh4\n",
        "stop_times.txt": "trip_id,arrival_time,departure_time,stop_id,stop_sequence\n"
                          + "".join(f"{t},08:00:00,08:00:00,{t}_p1,0\n{t},08:05:00,08:05:00,{t}_p2,1\n"
                                    for t in ["t_m1", "t_m1_jan", "t_ra", "t_rh", "t_b1"]),
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon,location_type,parent_station\n"
                     "ST1,Station,48.85,2.35,1,\nENT1,Entrance,48.85,2.35,2,ST1\n"
                     + "".join(f"{t}_p{i},{t} {i},48.85,2.35,0,{'ST1' if t == 't_m1' and i == 1 else ''}\n"
                               for t in ["t_m1", "t_m1_jan", "t_ra", "t_rh", "t_b1"] for i in (1, 2)),
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,start_date,end_date\n"
                        "WEEK,1,1,1,1,1,0,0,20261130,20261231\nJAN,1,1,1,1,1,0,0,20270101,20270131\n",
        "calendar_dates.txt": "service_id,date,exception_type\nWEEK,20261225,2\n",
        "shapes.txt": "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n"
                      + "".join(f"sh{i},48.85,2.35,0\nsh{i},48.86,2.36,1\n" for i in range(1, 5)),
    }
    for name, body in files.items():
        (tmp_path / name).write_text(body, encoding="utf-8")
    out = tmp_path / "out.zip"
    counts = subset.build_subset(tmp_path, out, "2026-12-01", "2026-12-03")
    assert counts["routes"] == 2            # metro 1 + RER A (not Transilien H, not bus 38)
    assert counts["trips"] == 2             # the January trip does not run in the window
    assert counts["stop_times"] == 4
    assert counts["stops"] == 6             # 4 used + their station + the station's entrance
    assert counts["agency"] == 2
    assert counts["calendar"] == 1 and counts["calendar_dates"] == 1
    assert counts["shapes"] == 4


def test_reference_paths_are_consistent():
    assert config.REFERENCE_ZIP.parent == config.REFERENCE_DIR
    assert config.REFERENCE_ZIP.name in config.REFERENCE_SHA256_FILE.read_text()
