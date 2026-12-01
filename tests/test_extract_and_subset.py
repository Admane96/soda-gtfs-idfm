"""Getting the feed: live URL lookup (mocked, no network) and the subset builder."""
from __future__ import annotations

import csv
import zipfile

import pytest

from gtfs_dq import config, extract, subset

# What the IDFM dataset export really returns (UTF-8 with BOM, ';' separated)
EXPORT_SAMPLE = (
    "\ufefffilename;url\r\n"
    "IDFM_gtfs;https://data.iledefrance-mobilites.fr/api/explore/v2.1/catalog/datasets/"
    "offre-horaires-tc-gtfs-idfm/files/a925e164271e4bca93433756d6a340d1\r\n"
)


def test_parse_export_csv_returns_the_gtfs_url():
    url = extract.parse_export_csv(EXPORT_SAMPLE)
    assert url.endswith("/files/a925e164271e4bca93433756d6a340d1")


def test_parse_export_csv_without_gtfs_row_raises():
    with pytest.raises(LookupError):
        extract.parse_export_csv("filename;url\r\nreadme;https://x/readme.pdf\r\n")


class FakeResponse:
    def __init__(self, body: str = "", json_body=None, status: int = 200):
        self.content = body.encode("utf-8")
        self.text = body
        self._json = json_body
        self.status = status

    def raise_for_status(self):
        if self.status >= 400:
            raise extract.requests.HTTPError(f"HTTP {self.status}")

    def json(self):
        return self._json


class FakeSession:
    """Answers the CSV export and the records API with prepared responses."""

    def __init__(self, export: FakeResponse, records: FakeResponse):
        self.answers = {extract.EXPORT_CSV_URL: export, config.IDFM_DATASET_RECORDS: records}
        self.calls: list[str] = []

    def get(self, url, timeout):
        self.calls.append(url)
        return self.answers[url]


GTFS_FILE_URL = ("https://data.iledefrance-mobilites.fr/api/explore/v2.1/catalog/datasets/"
                 "offre-horaires-tc-gtfs-idfm/files/0123456789abcdef")


def test_latest_gtfs_url_reads_the_csv_export():
    session = FakeSession(FakeResponse(EXPORT_SAMPLE), FakeResponse(status=500))
    assert extract.latest_gtfs_url(session).endswith("/files/a925e164271e4bca93433756d6a340d1")
    assert session.calls == [extract.EXPORT_CSV_URL]


def test_empty_csv_export_falls_back_to_the_records_api():
    """First CI run: the CSV export came back with 0 rows."""
    records = {"total_count": 1, "results": [{"filename": "IDFM_gtfs", "url": {"url": GTFS_FILE_URL}}]}
    session = FakeSession(FakeResponse("filename;url\r\n"), FakeResponse("{}", json_body=records))
    assert extract.latest_gtfs_url(session) == GTFS_FILE_URL


def test_both_lookups_failing_falls_back_to_the_last_known_url(capsys):
    session = FakeSession(FakeResponse(status=503), FakeResponse("{}", json_body={"results": []}))
    assert extract.latest_gtfs_url(session) == config.LAST_KNOWN_GTFS_URL
    assert "falling back" in capsys.readouterr().out


def test_export_with_capitalised_header_and_comma_separator():
    text = "Filename,URL\r\nIDFM_gtfs," + GTFS_FILE_URL + "\r\n"
    assert extract.parse_export_csv(text) == GTFS_FILE_URL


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
