"""Turn the logged polls into one modelling table: transit x weather x calendar.

    python analysis/build_dataset.py
    python analysis/build_dataset.py --out data/dataset.parquet

Pipeline:
  1. Read every gzipped poll file under data/observations/.
  2. Collapse the append-only observations to ONE row per departure.
  3. Join hourly DWD weather on the UTC hour.
  4. Add Berlin calendar features.
  5. Write Parquet + print a data-quality report.

GROUND TRUTH, AND ITS KNOWN WEAKNESS
The BVG API reports the *current estimate* of a departure's delay. Once a vehicle
has departed it drops off the board, so the realised delay is never observed
directly: our label is the last estimate seen before departure. With a 30-minute
look-ahead polled every 15 minutes, that estimate is typically 0-15 minutes old.
`lead_time_s` records exactly how old it is for every row, so the error can be
quantified instead of assumed away.

There is a selection effect on top of that, and it is worth stating plainly in the
write-up: a delayed vehicle stays on the departure board *longer*, so it tends to be
observed closer to its real departure than a punctual one. Label quality is
therefore not uniform across the target range -- it is best exactly where the delays
are largest.
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
from pathlib import Path

import pandas as pd

import calendar_de
import fetch_health
import fetch_weather

ROOT = Path(__file__).resolve().parent.parent
OBS_GLOB = str(ROOT / "data" / "observations" / "*" / "*.ndjson.gz")
RT_GLOB = str(ROOT / "data" / "gtfsrt" / "*" / "*.ndjson.gz")
ROUTES_CSV = Path(__file__).resolve().parent / "vbb_routes.csv"
DEFAULT_OUT = ROOT / "data" / "dataset.parquet"

KEY = ["trip_id", "stop_id", "planned_when"]
# Carried through from the last observation of each departure.
CARRY = ["line_name", "product", "direction", "platform", "planned_platform", "source"]
# label_source (added by dedupe_across_sources) records which feed the label came from.


def load_observations(pattern: str = OBS_GLOB) -> pd.DataFrame:
    files = sorted(glob.glob(pattern))
    if not files:
        raise SystemExit(f"no poll files matched {pattern} -- has the logger run?")
    rows = []
    for path in files:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            rows.extend(json.loads(line) for line in fh)
    df = pd.DataFrame(rows)
    print(f"{len(files):,} poll files -> {len(df):,} raw observations")
    return df


def load_gtfsrt(pattern: str = RT_GLOB) -> pd.DataFrame:
    """Read the VBB GTFS-RT capture and normalise it onto the logger's schema.

    Added 2026-09-12. The second source had been collected since 2026-08-23 but was
    invisible to this pipeline, which globbed only data/observations: about a
    million rows unused, and 16.2% of cycle slots where GTFS-RT holds the ONLY data
    (including much of the 2026-08-20..25 outage) simply absent from the analysis.

    GTFS-RT identifies a trip by route_id alone, with no line name and no vehicle
    type -- precisely the features the model depends on most (removing identity
    costs 0.19 ROC-AUC). analysis/vbb_routes.csv, built once from the static GTFS
    feed, supplies both; 37 of 37 route_ids in a live cycle resolved against it.
    """
    files = sorted(glob.glob(pattern))
    if not files:
        return pd.DataFrame()
    rows = []
    for path in files:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            rows.extend(json.loads(line) for line in fh)
    df = pd.DataFrame(rows)
    if df.empty:
        return df

    if ROUTES_CSV.exists():
        routes = pd.read_csv(ROUTES_CSV, dtype=str)
        df = df.merge(routes[["route_id", "line_name", "product"]],
                      on="route_id", how="left")
        # Product never has to be missing: in every VBB route_id the suffix after
        # the last "_" IS the GTFS route_type (verified on 1,259/1,259 routes), so
        # the vehicle type is recoverable even for ids absent from the lookup
        # table. The line NAME is not recoverable that way and stays missing.
        from fetch_gtfs_routes import ROUTE_TYPE_TO_PRODUCT
        suffix = df["route_id"].astype(str).str.rsplit("_", n=1).str[-1]
        df["product"] = df["product"].fillna(suffix.map(ROUTE_TYPE_TO_PRODUCT))
        unresolved = df["line_name"].isna().mean()
        if unresolved > 0.01:
            print(f"  ! {unresolved:.1%} of GTFS-RT rows have no route match -- "
                  f"re-run analysis/fetch_gtfs_routes.py, the feed has new routes")
    else:
        print(f"  ! {ROUTES_CSV.name} missing -- run analysis/fetch_gtfs_routes.py; "
              f"GTFS-RT rows will have no line_name/product")
        df["line_name"] = pd.NA
        df["product"] = pd.NA

    # trip_id lives in a different namespace from the logger's; prefix it so the
    # two can never be conflated when the sources are concatenated.
    df["trip_id"] = "rt:" + df["trip_id"].astype(str)
    df["direction"] = pd.NA
    df["platform"] = pd.NA
    df["planned_platform"] = pd.NA
    df["cancelled"] = (df.get("schedule_relationship", 0) == 1).astype(int)
    keep = ["observed_at", "stop_id", "trip_id", "line_name", "product", "direction",
            "planned_when", "when_est", "delay_s", "cancelled", "platform",
            "planned_platform", "source"]
    for c in keep:
        if c not in df.columns:
            df[c] = pd.NA
    print(f"{len(files):,} GTFS-RT files -> {len(df):,} raw observations")
    return df[keep]


def collapse_to_departures(df: pd.DataFrame) -> pd.DataFrame:
    """One row per departure, from the append-only observation stream.

    Uses first/last *rows* rather than a groupby aggregation on purpose: pandas'
    groupby `first`/`last` skip NaN, which would silently paper over departures that
    never had a realtime estimate. Those nulls are information -- keep them.
    """
    df = df.dropna(subset=["trip_id", "planned_when"]).copy()
    df["observed_at"] = pd.to_datetime(df["observed_at"], utc=True, errors="coerce")
    df["planned_when"] = pd.to_datetime(df["planned_when"], utc=True, errors="coerce")
    df = df.dropna(subset=["observed_at", "planned_when"]).sort_values("observed_at")

    last = df.drop_duplicates(KEY, keep="last")
    first = df.drop_duplicates(KEY, keep="first")[KEY + ["delay_s", "observed_at"]]

    out = last[KEY + CARRY + ["delay_s", "observed_at", "cancelled"]].rename(
        columns={"delay_s": "final_delay_s", "observed_at": "last_observed_at"}
    ).merge(
        first.rename(columns={"delay_s": "first_delay_s",
                              "observed_at": "first_observed_at"}),
        on=KEY, how="left",
    )

    counts = df.groupby(KEY, observed=True).size().rename("n_obs").reset_index()
    out = out.merge(counts, on=KEY, how="left")

    # Any observation flagging a cancellation cancels the departure.
    cancelled_any = df.groupby(KEY, observed=True)["cancelled"].max().rename(
        "cancelled_any").reset_index()
    out = out.merge(cancelled_any, on=KEY, how="left")
    out["cancelled"] = out["cancelled_any"].fillna(0).astype(int)
    out = out.drop(columns=["cancelled_any"])

    # How stale is the label? Positive = last seen before the planned departure.
    out["lead_time_s"] = (
        out["planned_when"] - out["last_observed_at"]
    ).dt.total_seconds()
    # How much the estimate moved while we watched -- a feature for the nowcast only.
    out["delay_drift_s"] = out["final_delay_s"] - out["first_delay_s"]

    print(f"collapsed to {len(out):,} departures "
          f"({len(df)/max(len(out),1):.2f} observations each on average)")
    return out


def dedupe_across_sources(df: pd.DataFrame) -> pd.DataFrame:
    """Merge the sources: one row per departure, freshest label across both.

    Both feeds watch the SAME physical departures, but identify trips in different
    namespaces, so a naive concat double-counts: measured 2026-09-12, 47.5% of
    (stop, planned_when, line) keys appeared in both sources, 329,620 rows. Feeding
    that to a model would put the same real event in train and test at once and
    inflate every metric.

    Matching is deliberately CONSERVATIVE. (stop, planned_when, line) is not a
    perfect identifier -- within the logger alone 5.8% of departures share one (two
    directions of the same line leaving the same minute), falling to 1.5% once
    direction is added, and GTFS-RT carries no direction at all. So the rule is:
    where the key already exists in the logger data, the GTFS-RT row is DISCARDED.
    The failure mode is therefore dropping a genuine record, never inventing a
    duplicate -- the safe direction for a dataset whose whole point is integrity.

    GTFS-RT then contributes exactly what it was added for: the slots the logger
    missed, including the 2026-08-20..25 outage.
    """
    if "source" not in df.columns or df["source"].nunique() < 2:
        return df
    key = ["stop_id", "planned_when", "line_name"]
    df = df.copy()
    df["label_source"] = df["source"]
    is_rt = df["source"] == "vbb-gtfsrt"
    k = (df["stop_id"].astype(str) + "|" + df["planned_when"].astype(str)
         + "|" + df["line_name"].astype(str))
    tr, rt = df[~is_rt].assign(_k=k[~is_rt]), df[is_rt].assign(_k=k[is_rt])

    # FRESHEST LABEL WINS (added 2026-10-05). On the 278,700 departures both sources
    # saw, the logger called 6.9% >=3 min late and GTFS-RT 10.3% -- the SAME trips.
    # GTFS-RT's last sighting was the later one in 99.8% of pairs (its feed keeps a
    # trip's passed stops for ~1 h, so it often sees the vehicle AFTER departure),
    # and large disagreements came with a median 51-min label-age gap: timing, not
    # measurement error. Preferring the logger row therefore kept the staler label
    # and understated delay by about a third. Now, where both sources have the
    # departure, the logger row is kept (it has direction and platform) but its
    # label is replaced by the GTFS-RT one whenever that was observed later.
    # Keys that are ambiguous inside the logger (5.8%: two directions, same minute)
    # are left untouched -- an unmatched label is safer than a mismatched one.
    amb = set(tr["_k"][tr["_k"].duplicated(keep=False)])
    rt_best = (rt[~rt["_k"].isin(amb)].sort_values("last_observed_at")
               .drop_duplicates("_k", keep="last").set_index("_k"))
    cand = tr[~tr["_k"].isin(amb) & tr["_k"].isin(rt_best.index)]
    # keep timestamps tz-aware: .values would strip the zone and break comparison
    rt_seen = pd.Series(rt_best.loc[cand["_k"], "last_observed_at"].tolist(), index=cand.index)
    idx = cand.index[(rt_seen > cand["last_observed_at"]).to_numpy()]
    src = rt_best.loc[tr.loc[idx, "_k"]]
    for c in ("final_delay_s", "last_observed_at"):
        df.loc[idx, c] = pd.Series(src[c].tolist(), index=idx)
    df.loc[idx, "label_source"] = "vbb-gtfsrt"
    df.loc[idx, "lead_time_s"] = (df.loc[idx, "planned_when"]
                                  - df.loc[idx, "last_observed_at"]).dt.total_seconds()
    df.loc[idx, "delay_drift_s"] = df.loc[idx, "final_delay_s"] - df.loc[idx, "first_delay_s"]

    seen = set(tr["_k"])
    drop_mask = pd.Series(False, index=df.index)
    drop_mask.loc[rt.index] = rt["_k"].isin(seen).values
    dropped = int(drop_mask.sum())
    out = df[~drop_mask]
    print(f"cross-source dedupe: dropped {dropped:,} GTFS-RT duplicates; kept {len(out):,} "
          f"({int(is_rt.sum()) - dropped:,} unique to GTFS-RT); "
          f"{len(idx):,} logger labels replaced by a fresher GTFS-RT label")
    return out


WEATHER_COLS = ["temp_c", "humidity_pct", "precip_mm",
                "precip_form", "wind_ms", "wind_dir_deg"]


def join_weather(df: pd.DataFrame) -> pd.DataFrame:
    """Join DWD hourly weather on the UTC hour of the planned departure.

    DWD's MESS_DATUM is a UTC hour stamp, so this is a direct merge -- no timezone
    conversion, which is also why the join is done on UTC while every *calendar*
    feature is built from local Berlin time.

    Fetches the whole `/recent/` archive rather than only the dates we need: the
    DWD endpoint serves one zip per category regardless, so a date filter would
    save no bandwidth and could only ever discard usable rows.
    """
    print("\nfetching DWD weather (full /recent/ archive)")
    rows = fetch_weather.fetch(None)
    if not rows:
        print("  ! no weather returned -- continuing without it")
        return df.assign(**{c: pd.NA for c in WEATHER_COLS})

    w = pd.DataFrame(rows)
    w["hour_utc"] = pd.to_datetime(w["timestamp_utc"], format="%Y%m%d%H", utc=True)
    for c in WEATHER_COLS:
        w[c] = pd.to_numeric(w.get(c), errors="coerce")
    w = w.drop(columns=["timestamp_utc"])

    df = df.copy()
    df["hour_utc"] = df["planned_when"].dt.floor("h")
    merged = df.merge(w, on="hour_utc", how="left")

    first, latest = w["hour_utc"].min(), w["hour_utc"].max()
    matched = merged["temp_c"].notna().mean()
    print(f"  {len(w):,} hourly rows covering {first} -> {latest}")
    print(f"  weather matched for {matched:.1%} of departures")
    if matched < 0.95:
        ahead = (df["hour_utc"] > latest).mean()
        print(f"  -> {ahead:.1%} of departures are later than the newest weather hour. "
              f"DWD publishes with a ~16 h lag, so the most recent day is never "
              f"available yet; re-run after the lag has passed to fill these in.")
    return merged


def add_derived_weather(df: pd.DataFrame) -> pd.DataFrame:
    """A few interpretable weather flags, kept explicit for the driver analysis."""
    out = df.copy()
    out["is_snow"] = out["precip_form"].isin([7, 8])       # 7 = snow, 8 = rain+snow
    out["is_rain"] = out["precip_form"].isin([6, 8])
    out["is_wet"] = out["precip_mm"].fillna(0) > 0
    out["is_freezing"] = out["temp_c"] < 0
    out["is_hot"] = out["temp_c"] > 28                      # rail/overhead-line heat
    return out


def join_health(df: pd.DataFrame) -> pd.DataFrame:
    """Join weekly RKI illness series on the ISO week of the planned departure.

    Hypothesis (Dr. Schütze, SFZ, 15 Dec 2026): in infection waves BVG runs fewer
    vehicles because too few spare drivers are available. Sick notes follow
    infection with a delay, so every series is also joined one week earlier
    (`*_lag1`). The test is on cancellations and missing trips, not only delay.

    The week is taken in Berlin local time, the same clock the RKI uses for its
    reporting weeks.
    """
    print("\nfetching RKI respiratory-illness data (weekly, Berlin)")
    try:
        weekly = fetch_health.fetch(write=True)
    except Exception as exc:
        print(f"  ! RKI fetch failed ({type(exc).__name__}: {exc}) -- continuing without it")
        return df
    if weekly.empty:
        print("  ! no RKI data returned -- continuing without it")
        return df

    lag = weekly.copy()
    # Shift by one calendar week via the date, not the row order, so gaps stay gaps.
    monday = pd.to_datetime(lag.index + "-1", format="%G-W%V-%u")
    nxt = (monday + pd.Timedelta(days=7)).isocalendar()
    lag.index = nxt["year"].astype(str) + "-W" + nxt["week"].astype(int).map("{:02d}".format)
    lag = lag.add_suffix("_lag1")
    features = weekly.join(lag, how="outer")

    df = df.copy()
    local = df["planned_when"].dt.tz_convert("Europe/Berlin").dt.isocalendar()
    df["iso_week"] = local["year"].astype(str) + "-W" + local["week"].astype(int).map("{:02d}".format)
    merged = df.merge(features, left_on="iso_week", right_index=True, how="left")
    matched = merged["are_berlin"].notna().mean() if "are_berlin" in merged else 0.0
    print(f"  {weekly.shape[1]} series, {len(weekly)} weeks; "
          f"ARE matched for {matched:.1%} of departures "
          f"(the current week is published with a lag of a few days)")
    return merged


def report(df: pd.DataFrame) -> None:
    print("\n" + "=" * 62)
    print("DATA QUALITY REPORT")
    print("=" * 62)
    print(f"departures            {len(df):,}")
    print(f"planned_when span     {df['planned_when'].min()}  ->  {df['planned_when'].max()}")
    print(f"stops / lines         {df['stop_id'].nunique()} / {df['line_name'].nunique()}")
    print(f"cancelled             {int(df['cancelled'].sum()):,} "
          f"({df['cancelled'].mean():.2%})")

    print("\nobservations per departure:")
    print(df["n_obs"].value_counts().sort_index().to_string())

    print("\nlead_time_s (planned - last seen; how stale the label is):")
    lt = df["lead_time_s"].describe(percentiles=[0.05, 0.25, 0.5, 0.75, 0.95])
    print((lt / 60).round(2).to_string() + "   [minutes]")
    print(f"  negative (seen at/after planned departure): {(df['lead_time_s'] < 0).mean():.1%}")

    live = df[df["cancelled"] == 0]
    d = live["final_delay_s"].dropna()
    if len(d):
        print(f"\nfinal_delay_s (non-cancelled, n={len(d):,}, "
              f"{live['final_delay_s'].isna().mean():.1%} without realtime):")
        print(f"  mean {d.mean()/60:6.2f} min | median {d.median()/60:6.2f} min | "
              f"p95 {d.quantile(0.95)/60:6.2f} min | max {d.max()/60:6.2f} min")
        print(f"  share > 3 min {(d > 180).mean():.1%} | > 5 min {(d > 300).mean():.1%} | "
              f"early (< 0) {(d < 0).mean():.1%}")
        print("  NOTE: MAE is minimised by the median, RMSE by the mean. On a "
              "distribution this skewed they disagree -- report both.")

    print("\nby product:")
    prod = live.groupby("product")["final_delay_s"].agg(["size", "mean", "median"])
    print((prod.assign(mean=lambda x: x["mean"] / 60,
                       median=lambda x: x["median"] / 60).round(2)).to_string())

    nan_cols = df.columns[df.isna().any()]
    if len(nan_cols):
        print("\nmissing values:")
        for c in nan_cols:
            print(f"  {c:<20} {df[c].isna().mean():6.1%}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="Parquet output path")
    ap.add_argument("--no-weather", action="store_true",
                    help="skip the DWD fetch (offline / quick structural check)")
    ap.add_argument("--no-health", action="store_true",
                    help="skip the RKI respiratory-illness fetch")
    args = ap.parse_args()

    obs = load_observations()
    obs["source"] = "transport.rest"
    rt = load_gtfsrt()
    if not rt.empty:
        raw = pd.concat([obs, rt], ignore_index=True)
        print(f"combined: {len(raw):,} raw observations from "
              f"{raw['source'].nunique()} sources")
    else:
        raw = obs
        print("no GTFS-RT data found -- using the logger source only")
    df = dedupe_across_sources(collapse_to_departures(raw))

    if args.no_weather:
        print("\nskipping weather (--no-weather)")
    else:
        df = add_derived_weather(join_weather(df))

    if args.no_health:
        print("\nskipping RKI illness data (--no-health)")
    else:
        df = join_health(df)

    df = calendar_de.add_calendar_features(df, "planned_when")
    report(df)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out, index=False)
    print(f"\nwrote {out}  ({len(df):,} rows x {len(df.columns)} cols, "
          f"{out.stat().st_size/1024:.0f} kB)")


if __name__ == "__main__":
    main()
