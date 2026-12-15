"""Service supply vs illness and weather: are trips missing, and when?

Follow-up to illness_weather_relations.py (15 Dec 2026). That test used the
`cancelled` flag only. The SFZ hypothesis (Dr. Schütze) is about trips that do not
run because drivers are off sick, and those are not always flagged.

WHAT "PLANNED" MEANS HERE
transport.rest is a HAFAS departure board: it lists every departure in the
timetable, with realtime when the vehicle reports it and `cancelled` when dispatch
enters a cancellation. So for the transport.rest source every row is a planned
trip, and a planned trip can end up as
    confirmed     realtime delay seen (from either feed)
    cancelled     flagged by dispatch
    unconfirmed   in the timetable, never flagged, never any realtime ("ghost")
`missing = cancelled + unconfirmed` is the measure of trips that probably did not
run as planned. Unconfirmed is noisy: some U-Bahn trips never carry realtime, so
every rate is compared with the same line, stop, hour and day type on other days.

STOP CLOSURES ARE SEPARATED
On a few days every bus line at one stop is cancelled at once (9-10 Sep and 3-4
Nov at Zoologischer Garten). That is a closure or diversion, not staff shortage.
A (day, stop, line) cell with >= 50 % cancelled is counted as a closure and left
out of the staff test.

REALTIME FEED OUTAGES ARE SEPARATED
On 22-25 Sep almost no U-Bahn departure carried realtime (89-100 % unconfirmed),
which is a data-feed outage, not missing trains. A (day, product) with an
unconfirmed rate above 3x that product's median and above 20 % is treated as an
outage; its unconfirmed trips are not counted as missing. Cancellations, which do
not depend on the realtime feed, are tested separately as the clean measure.

CONTROL GROUP
BVG runs bus, tram and U-Bahn. The S-Bahn is run by DB (S-Bahn Berlin GmbH) with
its own staff. If BVG driver sickness thins BVG service, BVG products should react
to illness and the S-Bahn should not. Comparing the two removes everything both
share (season, weather, darkness, logger changes).

    python analysis/experiments/service_supply.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "service_supply"
RNG = np.random.default_rng(20261216)
N_BOOT = 1000
BVG = {"bus", "tram", "subway"}
ILL = ["are_berlin", "are_berlin_35_59", "flu_incidence_berlin", "covid_7d_incidence_berlin",
       "ww_sarscov2", "sari_national"]


def load() -> pd.DataFrame:
    df = pd.read_parquet(ROOT / "data" / "dataset.parquet")
    local = df["planned_when"].dt.tz_convert("Europe/Berlin")
    df["date"] = pd.to_datetime(local.dt.date)
    df["unconfirmed"] = (df["cancelled"] == 0) & df["final_delay_s"].isna()
    df["operator"] = np.where(df["product"].isin(BVG), "BVG",
                              np.where(df["product"] == "suburban", "S-Bahn", "DB regional"))
    return df


def mark_closures(p: pd.DataFrame) -> pd.DataFrame:
    cell = p.groupby(["date", "stop_id", "line_name"])["cancelled"].agg(["mean", "size"])
    closed = cell[(cell["mean"] >= 0.5) & (cell["size"] >= 4)].index
    p = p.copy()
    p["closure"] = p.set_index(["date", "stop_id", "line_name"]).index.isin(closed)
    return p


def coverage_ok(p: pd.DataFrame) -> pd.Series:
    """Days on which the HAFAS logger saw at least 70 % of a normal day for that weekday."""
    n = p.groupby("date").size()
    wd = n.index.weekday
    ref = n.groupby(wd).transform("median")
    return (n >= 0.7 * ref)


def ols(y, X):
    return np.linalg.lstsq(X, y, rcond=None)[0]


def daily_design(d: pd.DataFrame, extra: list[str]) -> np.ndarray:
    X = pd.DataFrame({"const": 1.0, "t": (d.index - d.index.min()).days.astype(float)}, index=d.index)
    X["hol"] = d["hol"].astype(float)
    for c in ["temp", "rain"] + extra:
        X[c] = (d[c] - d[c].mean()) / d[c].std()
    X["t"] = (X["t"] - X["t"].mean()) / X["t"].std()
    wd = pd.get_dummies(d.index.weekday, prefix="wd", drop_first=True).astype(float)
    wd.index = d.index
    return pd.concat([X, wd], axis=1)


def boot_coef(d: pd.DataFrame, y: str, feat: str) -> tuple[float, float, float, int]:
    d = d.dropna(subset=[y, feat, "temp", "rain"])
    X = daily_design(d, [feat])
    k = list(X.columns).index(feat)
    Xv, yv = X.to_numpy(), d[y].to_numpy()
    est = ols(yv, Xv)[k]
    weeks = d["iso_week"].to_numpy()
    uniq = np.unique(weeks)
    idx = {w: np.flatnonzero(weeks == w) for w in uniq}
    draws = []
    for _ in range(N_BOOT):
        ii = np.concatenate([idx[w] for w in RNG.choice(uniq, len(uniq))])
        draws.append(ols(yv[ii], Xv[ii])[k])
    lo, hi = np.percentile(draws, [2.5, 97.5])
    return est, lo, hi, len(uniq)


def part_a_supply(df: pd.DataFrame) -> pd.DataFrame:
    print("\n=== A. Planned trips that did not run as planned (HAFAS source) ===")
    p = df[df["source"] == "transport.rest"]
    p = mark_closures(p)
    ok = coverage_ok(p)
    good_days = ok[ok].index
    print(f"HAFAS days: {len(ok)}, with full coverage: {len(good_days)} "
          f"(dropped: {', '.join(str(x.date()) for x in ok[~ok].index)})")
    p = p[p["date"].isin(good_days)]
    clos = p[p["closure"]]
    print(f"closure cells: {clos.groupby(['date','stop_id','line_name']).ngroups}, "
          f"{len(clos):,} departures; top days:")
    print(clos.groupby("date").size().sort_values(ascending=False).head(6).to_string())

    q = p[~p["closure"]].copy()
    un = q.groupby(["date", "product"])["unconfirmed"].mean()
    med = un.groupby(level="product").transform("median")
    outage = un[(un > 3 * med) & (un > 0.2)]
    print("\nrealtime feed outages (day, product, unconfirmed share):")
    print(outage.round(3).to_string() if len(outage) else "  none")
    q["outage"] = q.set_index(["date", "product"]).index.isin(outage.index)
    q["missing"] = (q["cancelled"] == 1) | (q["unconfirmed"] & ~q["outage"])
    # Compare every departure with its own slot: line x stop x hour x day type.
    q["daytype"] = np.where(q["is_full_traffic_day"], "work", "other")
    slot = ["line_name", "stop_id", "hour", "daytype"]
    q["missing_excess"] = q["missing"] - q.groupby(slot)["missing"].transform("mean")
    q["cancel_excess"] = q["cancelled"] - q.groupby(slot)["cancelled"].transform("mean")

    by = q.groupby(["date", "operator"]).agg(
        planned=("missing", "size"), cancelled=("cancelled", "mean"),
        unconfirmed=("unconfirmed", "mean"), missing=("missing", "mean"),
        missing_excess=("missing_excess", "mean"),
        cancel_excess=("cancel_excess", "mean")).reset_index()
    print("\nmean daily rates by operator:")
    print(by.groupby("operator")[["planned", "cancelled", "unconfirmed", "missing"]].mean().round(4).to_string())

    day = q.groupby("date").agg(temp=("temp_c", "mean"), rain=("precip_mm", "sum"),
                                hol=("is_full_traffic_day", lambda s: float(not s.any())),
                                iso_week=("iso_week", "first"),
                                **{c: (c, "first") for c in ILL + [f"{c}_lag1" for c in ILL]})
    w = by.pivot(index="date", columns="operator", values="missing_excess")
    day["bvg_excess"] = w["BVG"] * 100
    day["sbahn_excess"] = w["S-Bahn"] * 100
    day["gap"] = day["bvg_excess"] - day["sbahn_excess"]
    bb = q[q["product"] == "bus"].groupby("date")["missing_excess"].mean() * 100
    day["bus_excess"] = bb
    c = by.pivot(index="date", columns="operator", values="cancel_excess")
    day["bvg_cancel_excess"] = c["BVG"] * 100
    day["cancel_gap"] = (c["BVG"] - c["S-Bahn"]) * 100
    day.to_csv(OUT / "daily_supply.csv")

    print("\nillness vs extra missing trips (percentage points per +1 SD of illness;"
          " controls: trend, weekday, holiday, temperature, rain; 95 % CI, week-block bootstrap):")
    rows = []
    print("daily outcome spread (pp): " + ", ".join(
        f"{y} SD {day[y].std():.2f}" for y in ["bvg_excess", "sbahn_excess", "gap", "bvg_cancel_excess", "cancel_gap"]))
    for y in ["bvg_excess", "bus_excess", "sbahn_excess", "gap", "bvg_cancel_excess", "cancel_gap"]:
        for f in ILL + [f"{c}_lag1" for c in ILL]:
            if day[f].notna().mean() < 0.6:
                continue
            e, lo, hi, nw = boot_coef(day, y, f)
            rows.append({"outcome": y, "illness": f, "coef_pp": e, "lo": lo, "hi": hi,
                         "excl0": (lo > 0) or (hi < 0), "weeks": nw})
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "illness_vs_missing.csv", index=False)
    for y in res["outcome"].unique():
        print(f"\n  {y}")
        print(res[res["outcome"] == y].set_index("illness")[["coef_pp", "lo", "hi", "excl0", "weeks"]]
              .round(3).to_string())
    n_tests, n_hit = len(res), int(res["excl0"].sum())
    print(f"\n  {n_hit} of {n_tests} intervals exclude 0 (about {0.05*n_tests:.1f} expected by chance)")
    return day


def part_b_weather(df: pd.DataFrame) -> None:
    print("\n=== B. Weather, hour by hour (departure level) ===")
    d = df[(df["cancelled"] == 0) & df["final_delay_s"].notna()].copy()
    d["daytype"] = np.where(d["is_full_traffic_day"], "work", "other")
    slot = ["line_name", "stop_id", "hour", "daytype"]
    d["delay_min"] = d["final_delay_s"] / 60
    d["resid"] = d["delay_min"] - d.groupby(slot)["delay_min"].transform("mean")
    d["late5"] = (d["final_delay_s"] > 300).astype(float)
    d["late5_resid"] = d["late5"] - d.groupby(slot)["late5"].transform("mean")
    d = d[d["resid"].notna() & d["late5_resid"].notna()]  # rows with a missing slot key
    d["windy"] = d["wind_ms"] >= 8          # ~Beaufort 5, fresh breeze
    d["heavy_rain"] = d["precip_mm"] >= 1.0
    flags = {"rain (any)": "is_wet", "rain >= 1 mm/h": "heavy_rain", "snow": "is_snow",
             "below 0 °C": "is_freezing", "wind >= 8 m/s": "windy"}
    dates = d["date"].to_numpy()
    uniq = np.unique(dates)
    idx = {x: np.flatnonzero(dates == x) for x in uniq}
    rows = []
    for prod in ["all", "bus", "tram", "subway", "suburban"]:
        s = d if prod == "all" else d[d["product"] == prod]
        sd = s["date"].to_numpy()
        sidx = {x: np.flatnonzero(sd == x) for x in np.unique(sd)}
        days = np.array(list(sidx))
        for label, col in flags.items():
            m = s[col].fillna(False).to_numpy().astype(bool)
            if m.sum() < 500:
                continue
            r = s["resid"].to_numpy()
            l5 = s["late5_resid"].to_numpy()
            est = r[m].mean() - r[~m].mean()
            est5 = l5[m].mean() - l5[~m].mean()
            draws = []
            for _ in range(300):
                ii = np.concatenate([sidx[x] for x in RNG.choice(days, len(days))])
                mm = m[ii]
                if mm.sum() == 0 or (~mm).sum() == 0:
                    continue
                draws.append(r[ii][mm].mean() - r[ii][~mm].mean())
            lo, hi = np.percentile(draws, [2.5, 97.5])
            rows.append({"product": prod, "weather": label, "hours_share": m.mean(),
                         "extra_delay_s": est * 60, "lo_s": lo * 60, "hi_s": hi * 60,
                         "extra_late5_pp": est5 * 100, "excl0": (lo > 0) or (hi < 0)})
    res = pd.DataFrame(rows)
    res.to_csv(OUT / "weather_hourly.csv", index=False)
    print("extra delay vs the same line/stop/hour/day type in other weather "
          "(seconds; 95 % CI, day-block bootstrap):")
    print(res.round({"hours_share": 3, "extra_delay_s": 1, "lo_s": 1, "hi_s": 1,
                     "extra_late5_pp": 2}).to_string(index=False))


def part_c_optimism(df: pd.DataFrame) -> None:
    print("\n=== C. Does the board get worse or better as departure approaches? ===")
    d = df[(df["cancelled"] == 0) & df["first_delay_s"].notna() & df["final_delay_s"].notna()
           & (df["n_obs"] >= 2)].copy()
    d["drift"] = d["final_delay_s"] - d["first_delay_s"]
    worse = (d["drift"] >= 60).mean()
    better = (d["drift"] <= -60).mean()
    print(f"departures seen at least twice with realtime: {len(d):,}")
    print(f"  delay grew by >= 1 min after first shown: {worse:.1%}")
    print(f"  delay shrank by >= 1 min:                {better:.1%}")
    print(f"  ratio worse : better = {worse/better:.1f} : 1")
    t = d.groupby("product").apply(lambda s: pd.Series({
        "n": len(s), "worse": (s["drift"] >= 60).mean(), "better": (s["drift"] <= -60).mean(),
        "mean_drift_s": s["drift"].mean()}), include_groups=False)
    t["ratio"] = t["worse"] / t["better"]
    print(t.round(3).to_string())
    t.to_csv(OUT / "board_drift.csv")

    # lead_time_s is planned minus LAST seen. For the board question we need planned
    # minus FIRST seen: how far ahead the passenger first saw a realtime number.
    # Rows first seen after the planned time are left out (the bus was already late).
    d["first_lead_s"] = (d["planned_when"] - d["first_observed_at"]).dt.total_seconds()
    d = d[d["first_lead_s"] > 0]
    print(f"\nfirst seen before the planned time: {len(d):,} departures")
    d["lead_min"] = pd.cut(d["first_lead_s"] / 60, [0, 5, 10, 20, 40, np.inf],
                           labels=["0-5", "5-10", "10-20", "20-40", ">=40"])
    lt = d.groupby("lead_min", observed=True).apply(lambda s: pd.Series({
        "n": len(s), "worse": (s["drift"] >= 60).mean(), "better": (s["drift"] <= -60).mean(),
        "mean_drift_s": s["drift"].mean()}), include_groups=False)
    lt["ratio"] = lt["worse"] / lt["better"]
    print("\nby minutes between first realtime and planned departure:")
    print(lt.round(3).to_string())
    lt.to_csv(OUT / "board_drift_by_lead.csv")
    shown_ok = d[d["first_delay_s"].abs() < 60]
    print(f"\nfirst shown on time (|delay| < 1 min): {len(shown_ok):,} departures")
    for k in (2, 3, 5):
        print(f"  ended {k}+ min late: {(shown_ok['final_delay_s'] >= 60 * k).mean():.1%}")
    so = shown_ok[shown_ok["first_lead_s"].between(300, 1200)]
    print(f"  same, first shown 5-20 min ahead ({len(so):,}): "
          f"{(so['final_delay_s'] >= 180).mean():.1%} ended 3+ min late")


def part_d_coverage(df: pd.DataFrame) -> None:
    print("\n=== D. Logger coverage check ===")
    n = df.groupby(["date", "source"]).size().unstack(fill_value=0)
    n["week"] = n.index.isocalendar().week.values
    print(n.groupby("week").mean().round(0).to_string())


def main() -> None:
    OUT.mkdir(exist_ok=True)
    df = load()
    print(f"{len(df):,} departures {df['date'].min().date()} -> {df['date'].max().date()}")
    part_d_coverage(df)
    part_a_supply(df)
    part_b_weather(df)
    part_c_optimism(df)


if __name__ == "__main__":
    main()
