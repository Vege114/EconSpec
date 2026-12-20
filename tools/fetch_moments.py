"""Extract the public BEA annual sample. No engine, API key or third-party packages.

Emit a new input to stdout, or use --check PATH to compare selected rows and
whole-file digests against a frozen input. Never silently update a vintage.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

BASE = "https://apps.bea.gov/national/"
SOURCES = {
    "nipa": (
        BASE + "Release/TXT/NipaDataA.txt",
        {
            "A455RC": "T11400:17",
            "B456RC": "T11400:18",
            "A460RC": "T11400:20",
            "W325RC": "T11400:23",
            "W326RC": "T11400:24",
        },
    ),
    "assets": (BASE + "FixedAssets/Release/TXT/FixedAssets.txt", {"k1pnofi2es00": "FAAt601:4"}),
}
HEADER = b"%SeriesCode,Period,Value"
MAX_DOWNLOAD = 64 * 1024 * 1024


def download(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        if response.status != 200 or response.headers.get_content_type() != "text/plain":
            raise ValueError(f"Expected a complete text file from {url}.")
        body = response.read(MAX_DOWNLOAD + 1)
        if len(body) > MAX_DOWNLOAD:
            raise ValueError(f"Unexpectedly large BEA release at {url}.")
        size = response.headers.get("Content-Length")
        if size is not None and len(body) != int(size):
            raise ValueError(f"Partial download from {url}.")
        return body, response.headers["Last-Modified"]


def extract(name, start, end):
    url, codes = SOURCES[name]
    registry, _ = download(url.rsplit("/", 1)[0] + "/SeriesRegister.txt")
    selected = {}
    for line in csv.reader(registry.decode("latin-1").splitlines()):
        if line and line[0] in codes:
            code = line[0]
            if (
                code in selected
                or len(line) < 6
                or line[2:5] != ["Current Dollars", "Level", "-6"]
                or codes[code] not in line[5].split("|")
            ):
                raise ValueError(f"Unexpected units, line or duplicate for {code}.")
            selected[code] = codes[code]
    if selected != codes:
        raise ValueError(f"Missing series in {name} registry.")
    body, modified = download(url)
    lines = body.splitlines()
    if not lines or lines[0] != HEADER or not modified:
        raise ValueError(f"Check {name} header and vintage.")
    expected = {(code, year) for code in codes for year in range(start, end + 1)}
    prefixes = tuple(code.encode("ascii") + b"," for code in codes)
    rows = []
    for line in lines:
        if line.startswith(prefixes):
            raw = line.decode("ascii")
            code, period, _ = next(csv.reader([raw], strict=True))
            year = int(period)
            if start <= year <= end:
                if (code, year) not in expected:
                    raise ValueError(f"Repeated observation {code} / {period}.")
                expected.remove((code, year))
                rows.append(raw)
    if expected:
        raise ValueError(f"Missing observations {sorted(expected)}.")
    return {
        "url": url,
        "last_modified": modified,
        "file_sha256": hashlib.sha256(body).hexdigest(),
        "rows_sha256": hashlib.sha256(("\n".join(rows) + "\n").encode("ascii")).hexdigest(),
        "rows": rows,
    }


def fetch():
    return {
        "source": {
            "publisher": "U.S. Bureau of Economic Analysis",
            "sector": "Nonfinancial corporate business",
            "frequency": "annual",
            "unit": "million current USD",
            "retrieved_utc": datetime.now(UTC).date().isoformat(),
            "nipa": extract("nipa", 1991, 2025),
            "assets": extract("assets", 1990, 2025),
        },
        "design": {
            "early_end": 2005,
            "fit_end": 2020,
            "weights": {
                "early": {"labor_share": 1, "depreciation_share": 1},
                "late": {"labor_share": 1, "depreciation_share": 1},
            },
            "bootstrap": {"block_years": 3, "draws": 499, "seed": 2601},
        },
        "policy": {
            "years_per_period": 25,
            "alternative_years_per_period": 15,
            "markup_sensitivity": "6/5",
            "parameters": {
                "productivity": 6,
                "beta": 1,
                "population_growth": "1/4",
                "initial_capital": 8,
                "baseline_tax": "1/10",
                "payroll_tax": "3/20",
            },
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", type=Path, help="Compare BEA releases with a saved input.")
    args = parser.parse_args()
    fresh = fetch()
    if not args.check:
        print(json.dumps(fresh, indent=2))
        return 0
    previous = json.loads(args.check.read_text(encoding="utf-8"))["source"]
    unchanged = True
    for key in ("publisher", "sector", "frequency", "unit"):
        if previous.get(key) != fresh["source"][key]:
            print("changed", key)
            unchanged = False
    for name in SOURCES:
        old, new = previous[name], fresh["source"][name]
        diff = [key for key in new if old.get(key) != new[key]]
        print(name, "changed " + ", ".join(diff) if diff else "unchanged")
        unchanged &= not diff
    return int(not unchanged)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        sys.exit(str(exc))
