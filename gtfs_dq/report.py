"""Render the HTML report published on GitHub Pages."""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from gtfs_dq import config

DIMENSIONS = ["schema", "volume", "completeness", "validity", "uniqueness", "integrity",
              "consistency", "plausibility", "timeliness"]


def _load(label: str) -> dict | None:
    path = config.REPORTS_DIR / f"{label}_results.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def by_dimension(checks: list[dict]) -> list[dict]:
    table: dict[str, dict[str, int]] = defaultdict(lambda: {"passed": 0, "warn": 0, "failed": 0, "not_evaluated": 0})
    for c in checks:
        table[c["dimension"]][c["outcome"]] += 1
    order = DIMENSIONS + sorted(set(table) - set(DIMENSIONS))
    return [{"dimension": d, **table[d], "total": sum(table[d].values())} for d in order if d in table]


def by_contract(checks: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = defaultdict(list)
    for c in checks:
        out[c["contract"]].append(c)
    return dict(sorted(out.items()))


def write_report(out_dir: Path | None = None) -> Path:
    out_dir = out_dir or config.REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    env = Environment(loader=FileSystemLoader(config.TEMPLATES_DIR),
                      autoescape=select_autoescape(["html", "j2"]))
    env.filters["thousands"] = lambda n: f"{n:,}".replace(",", " ") if isinstance(n, (int, float)) else n
    runs = []
    for label in ("reference", "live"):
        data = _load(label)
        if data:
            data["dimensions"] = by_dimension(data["checks"])
            data["contracts"] = by_contract(data["checks"])
            data["findings"] = [c for c in data["checks"] if c["outcome"] != "passed"]
            runs.append(data)
    html = env.get_template("report.html.j2").render(runs=runs)
    target = out_dir / "index.html"
    target.write_text(html, encoding="utf-8")
    return target
