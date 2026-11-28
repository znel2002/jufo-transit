"""Fine-grained (one-minute) departure logger for a small number of stops.

The main logger polls four interchanges every ~15 minutes. That is enough to see
how a forecast changes over an hour, but it cannot say anything about the last
few minutes before a departure: on the 15-minute archive only 0.37% of forecasts
made less than five minutes ahead can be scored against a later poll. Countdowns
that stall, jump back up or vanish all happen between two polls.

This logger closes that gap for a short campaign (planned: 28 Nov 2026 to early
January 2027). It polls one or two stops every 60 seconds and keeps a shorter
look-ahead window, because only the final half hour matters here.

It is a separate stream on purpose:

* Its files go to ``data/fine/<UTC day>/`` and never mix with the 15-minute
  archive in ``data/observations/``. The long series keeps exactly the cadence
  it has had since August, so nothing about it changes on 28 November.
* One file per 15-minute window (about 15 polls), not one per poll. A commit per
  minute would mean ~1,440 commits a day. Successive polls are almost identical,
  so one gzip stream per window also compresses far better than many small files.
* A window that is cut off (runner killed) is lost entirely, at most 15 minutes.
  That is the price of the compact format, and gaps stay visible in
  ``observed_at`` and in the ``.poll.json`` next to each file.

Usage:
    python -m transit_logger.fine                       # one 15-min window, 60 s cadence
    python -m transit_logger.fine --window 180          # short test window
    python -m transit_logger.fine --stops 900023201     # one stop only
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

API_BASE = "https://v6.bvg.transport.rest"

# Zoologischer Garten: the most bus-heavy of the four interchanges, and buses are
# where forecasts get revised most. Alexanderplatz: trams and buses, and close
# enough to school to time real departures there by hand.
FINE_STOPS = ["900023201", "900100003"]

DURATION_MIN = 30          # look-ahead per poll; only the last half hour matters here
RESULTS = 1000             # far above any real count, see logger.py for why
INTERVAL_S = 60            # one poll per stop per minute
WINDOW_S = 900             # one output file per 15 minutes
HTTP_TIMEOUT_S = 15
HTTP_RETRIES = 2           # short: a retry must not push the poll into the next minute
RETRY_BACKOFF_S = 2

FINE_DIR = Path(__file__).resolve().parent.parent / "data" / "fine"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fetch(client: httpx.Client, stop_id: str):
    """GET one stop's departures. Returns (payload, detail, fetch_ms)."""
    detail = ""
    started = time.monotonic()
    for attempt in range(1, HTTP_RETRIES + 1):
        try:
            resp = client.get(
                f"{API_BASE}/stops/{stop_id}/departures",
                params={"duration": DURATION_MIN, "results": RESULTS},
            )
            if resp.status_code == 200:
                return resp.json(), None, int((time.monotonic() - started) * 1000)
            detail = f"status={resp.status_code}"
            if resp.status_code < 500:
                break
        except Exception as exc:  # network errors are transient, a bad body is not ours to fix
            detail = repr(exc)[:300]
        if attempt < HTTP_RETRIES:
            time.sleep(RETRY_BACKOFF_S)
    return None, detail, int((time.monotonic() - started) * 1000)


def _parse(observed_at: str, stop_id: str, departures: list[dict]) -> list[dict]:
    """Same columns as the 15-minute archive, plus three that matter at the curb.

    ``station_id`` / ``station_name`` say which part of the interchange a vehicle
    leaves from (the hub id alone covers several bus bays and platforms), and
    ``prognosis_type`` separates a live forecast from a plain timetable entry.
    """
    rows: list[dict] = []
    for d in departures:
        line = d.get("line") or {}
        stop = d.get("stop") or {}
        rows.append(
            {
                "observed_at": observed_at,
                "stop_id": stop_id,
                "trip_id": d.get("tripId"),
                "line_name": line.get("name"),
                "product": line.get("product"),
                "direction": d.get("direction"),
                "planned_when": d.get("plannedWhen"),
                "when_est": d.get("when"),
                "delay_s": d.get("delay"),
                "cancelled": 1 if d.get("cancelled") else 0,
                "platform": d.get("platform"),
                "planned_platform": d.get("plannedPlatform"),
                "station_id": stop.get("id"),
                "station_name": stop.get("name"),
                "prognosis_type": d.get("prognosisType"),
            }
        )
    return rows


def _paths(window_at: str) -> tuple[Path, Path]:
    out_dir = FINE_DIR / window_at[:10]
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = window_at[:19].replace(":", "").replace("-", "") + "Z"
    data = out_dir / f"{stamp}.ndjson.gz"
    n = 1
    while data.exists():
        data = out_dir / f"{stamp}_{n}.ndjson.gz"
        n += 1
    meta = data.with_name(data.name.replace(".ndjson.gz", ".poll.json"))
    return data, meta


def run_window(client: httpx.Client, stops: list[str], window_s: int, interval_s: int) -> int:
    """Poll every stop once per interval for one window, then write one file."""
    window_at = _utc_now_iso()
    started = time.monotonic()
    rows: list[dict] = []
    polls: list[dict] = []
    n_polls = max(1, window_s // interval_s)

    for i in range(n_polls):
        for stop_id in stops:
            observed_at = _utc_now_iso()
            payload, detail, fetch_ms = _fetch(client, stop_id)
            if payload is None:
                polls.append({"observed_at": observed_at, "stop_id": stop_id,
                              "status": "http_error", "detail": detail,
                              "fetch_ms": fetch_ms})
                print(f"  ! stop {stop_id}: {detail}", flush=True)
                continue
            try:
                departures = payload.get("departures", payload) if isinstance(payload, dict) else payload
                parsed = _parse(observed_at, stop_id, departures)
                rows.extend(parsed)
                polls.append({
                    "observed_at": observed_at, "stop_id": stop_id, "status": "ok",
                    "n": len(parsed), "fetch_ms": fetch_ms,
                    # When the upstream system last refreshed its real-time data
                    # (unix seconds). Lets the analysis tell "the forecast did not
                    # change" from "we were served a stale copy".
                    "realtime_updated_at": payload.get("realtimeDataUpdatedAt")
                    if isinstance(payload, dict) else None,
                })
            except Exception as exc:  # one bad response must not lose the window
                polls.append({"observed_at": observed_at, "stop_id": stop_id,
                              "status": "exception", "detail": repr(exc)[:300],
                              "fetch_ms": fetch_ms})
                print(f"  ! stop {stop_id}: {type(exc).__name__}: {exc}", flush=True)
        # Sleep to the next tick measured from the window start, so a slow
        # response does not make every later poll drift.
        if i < n_polls - 1:
            time.sleep(max(0.0, started + (i + 1) * interval_s - time.monotonic()))

    # Keep every snapshot of the same trip next to each other. The rows stay
    # complete and self-describing; only their order changes. Successive
    # snapshots of one trip differ in a few characters, so gzip shrinks a window
    # to about a third of the unsorted size (measured 28 Nov 2026).
    rows.sort(key=lambda r: (r["stop_id"], r["trip_id"] or "",
                             r["planned_when"] or "", r["observed_at"]))

    data_path, meta_path = _paths(window_at)
    # Write-then-rename: a window is either complete or absent, never half a file.
    tmp = data_path.with_suffix(".gz.tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, data_path)

    meta = {
        "window_at": window_at,
        "interval_s": interval_s,
        "duration_min": DURATION_MIN,
        "stops": stops,
        "n_rows": len(rows),
        "n_polls": len(polls),
        "n_failed": sum(1 for p in polls if p["status"] != "ok"),
        "polls": polls,
    }
    tmp_meta = meta_path.with_suffix(".json.tmp")
    tmp_meta.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_meta, meta_path)
    return len(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--window", type=int, default=WINDOW_S, metavar="SECONDS",
                    help=f"length of one output window (default {WINDOW_S})")
    ap.add_argument("--interval", type=int, default=INTERVAL_S, metavar="SECONDS",
                    help=f"gap between polls of the same stop (default {INTERVAL_S})")
    ap.add_argument("--stops", default=",".join(FINE_STOPS),
                    help="comma-separated stop ids (default: Zoo and Alexanderplatz)")
    args = ap.parse_args()

    stops = [s.strip() for s in args.stops.split(",") if s.strip()]
    headers = {"User-Agent": "jufo-transit-delay-study/0.1 (student research project)"}
    with httpx.Client(timeout=HTTP_TIMEOUT_S, headers=headers) as client:
        n = run_window(client, stops, args.window, args.interval)
    print(f"[{_utc_now_iso()}] fine window: {n} rows across {len(stops)} stops", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
