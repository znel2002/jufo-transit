"""Fetch Deutsche Bahn delay data for our four Berlin hubs from a public archive.

Why: our own logger has gaps (GitHub started it only every 13-18 hours in
December 2026, and 6-19 Nov is missing). BVG's live data is not archived anywhere,
so those gaps are lost for bus, tram and U-Bahn. The S-Bahn and the regional and
long-distance trains are run by DB, and DB's Timetables API is archived four times
a day by piebro/deutsche-bahn-data (all German stations since Nov 2025):

    https://github.com/piebro/deutsche-bahn-data
    https://huggingface.co/datasets/piebro/deutsche-bahn-data   (CC BY 4.0, data by DB)

One parquet file per month (about 350 MB, Germany-wide) appears around the 3rd of
the next month. This script downloads each month once, keeps only our stations
and writes data/db/db_berlin_YYYY-MM.csv.gz (a few MB). The download itself is
deleted again. sources.json records which archive commit each month came from.

    python analysis/fetch_db_archive.py                 # every published month not yet here
    python analysis/fetch_db_archive.py --months 2026-11 --force

Times in the archive are German local time (Europe/Berlin), as DB returns them.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "db"
REPO = "piebro/deutsche-bahn-data"
API = f"https://huggingface.co/api/datasets/{REPO}"
FILE_URL = f"https://huggingface.co/datasets/{REPO}/resolve/{{rev}}/monthly_processed_data/data-{{month}}.parquet"
FIRST_MONTH = "2026-08"  # our logger started 10 Aug 2026

# DB station numbers (EVA) -> our hub stop ids (BVG/VBB ids used everywhere else).
# Checked against the November 2026 file. The S-Bahn platforms have their own EVA;
# at Hauptbahnhof the deep level (tief) carries the regional and long-distance trains.
STATIONS = {
    "08089001": ("900100003", "Alexanderplatz (S)"),
    "08011155": ("900100003", "Alexanderplatz (Fern/Regional)"),
    "08089046": ("900023201", "Zoologischer Garten (S)"),
    "08010406": ("900023201", "Zoologischer Garten (Fern/Regional)"),
    "08089045": ("900120004", "Warschauer Straße (S)"),
    "08089021": ("900003201", "Hauptbahnhof (S-Bahn)"),
    "08011160": ("900003201", "Hauptbahnhof"),
    "08098160": ("900003201", "Hauptbahnhof (tief)"),
}


def published(client: httpx.Client) -> tuple[dict[str, str], str]:
    """Months available in the archive, and the archive's current commit."""
    r = client.get(f"{API}/tree/main/monthly_processed_data")
    r.raise_for_status()
    months = {}
    for item in r.json():
        name = item["path"].rsplit("/", 1)[-1]
        if name.startswith("data-") and name.endswith(".parquet"):
            months[name[5:12]] = item["path"]
    sha = client.get(API).json().get("sha", "main")
    return months, sha


def fetch_month(client: httpx.Client, month: str, rev: str) -> int:
    url = FILE_URL.format(rev=rev, month=month)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"{month}.parquet"
        with client.stream("GET", url, follow_redirects=True) as r:
            r.raise_for_status()
            with path.open("wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
        table = pq.read_table(path, filters=[("eva", "in", list(STATIONS))])
    df = table.to_pandas()
    df["stop_id"] = df["eva"].map(lambda e: STATIONS[e][0])
    df["platform_group"] = df["eva"].map(lambda e: STATIONS[e][1])
    df = df.sort_values(["time", "eva", "train_number"])
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / f"db_berlin_{month}.csv.gz", index=False)
    return len(df)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--months", nargs="*", help="YYYY-MM; default: all published since " + FIRST_MONTH)
    ap.add_argument("--force", action="store_true", help="refetch months already present")
    args = ap.parse_args()

    meta_path = OUT / "sources.json"
    meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
    with httpx.Client(timeout=httpx.Timeout(60, read=300),
                      headers={"User-Agent": "jufo-transit (school research project)"}) as client:
        avail, sha = published(client)
        wanted = args.months or sorted(m for m in avail if m >= FIRST_MONTH)
        for month in wanted:
            if month not in avail:
                print(f"{month}: not published yet")
                continue
            if (OUT / f"db_berlin_{month}.csv.gz").exists() and not args.force:
                print(f"{month}: already here")
                continue
            n = fetch_month(client, month, sha)
            meta[month] = {"rows": n, "archive_commit": sha,
                           "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "source": f"https://huggingface.co/datasets/{REPO}",
                           "license": "CC BY 4.0, data by Deutsche Bahn"}
            print(f"{month}: {n:,} rows")
    OUT.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(json.dumps(dict(sorted(meta.items())), indent=1) + "\n")


if __name__ == "__main__":
    main()
