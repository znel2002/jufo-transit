"""First look: do weather or respiratory illness move with BVG cancellations and delays?

Exploratory test, not the final analysis. Question from the SFZ call (Dr. Schütze,
15 Dec 2026): in infection waves BVG may run fewer vehicles because spare drivers
run short. Weather is tested alongside, because both change with the season.

Unit of analysis: one Berlin calendar day (all logged departures that day).
    outcomes   cancel_rate      share of departures marked cancelled
               mean_delay_min   mean final delay of non-cancelled departures
               late5_rate       share of non-cancelled departures > 5 min late
    weather    daily mean temp, precipitation sum, max wind, snow/freezing flags (DWD)
    illness    RKI weekly series for Berlin, this week and the week before
    controls   weekday, school/public holiday, linear time trend

Why the trend matters: illness rose steadily from August to December. Without a
trend term, anything else that drifts over the autumn (timetable changes, darker
evenings, construction, the logger itself) would be credited to illness.

Why block bootstrap: neighbouring days are not independent (an illness wave lasts
weeks), so ordinary p-values would be far too optimistic. Confidence intervals
resample whole ISO weeks.

    python analysis/experiments/illness_weather_relations.py [--dataset data/dataset.parquet]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "illness_weather"
RNG = np.random.default_rng(20261215)
N_BOOT = 2000

ILLNESS = ["are_berlin", "are_berlin_15_34", "are_berlin_35_59", "flu_incidence_berlin",
           "covid_7d_incidence_berlin", "ww_sarscov2", "grippeweb_are_osten", "sari_national"]
OUTCOMES = ["cancel_rate", "mean_delay_min", "late5_rate"]


def daily_table(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    local = df["planned_when"].dt.tz_convert("Europe/Berlin")
    df["date"] = local.dt.date
    live = df[df["cancelled"] == 0]
    g = df.groupby("date")
    gl = live.groupby("date")
    d = pd.DataFrame({
        "n_departures": g.size(),
        "cancel_rate": g["cancelled"].mean(),
        "mean_delay_min": gl["final_delay_s"].mean() / 60,
        "late5_rate": gl["final_delay_s"].apply(lambda s: (s.dropna() > 300).mean()),
        "temp_mean": g["temp_c"].mean(),
        "precip_sum_mm": df.drop_duplicates("hour_utc").groupby("date")["precip_mm"].sum(min_count=1),
        "wind_max": g["wind_ms"].max(),
        "snow_any": g["is_snow"].max().astype(float),
        "freezing_share": g["is_freezing"].mean(),
        "is_school_holiday": g["is_school_holiday"].max().astype(float),
        "is_public_holiday": g["is_public_holiday"].max().astype(float),
        "weekday": g["weekday"].first(),
        "iso_week": g["iso_week"].first(),
    })
    for c in ILLNESS + [f"{c}_lag1" for c in ILLNESS]:
        if c in df:
            d[c] = g[c].first()
    d.index = pd.to_datetime(d.index)
    d["t"] = (d.index - d.index.min()).days
    return d


def spearman(x: pd.Series, y: pd.Series) -> float:
    m = x.notna() & y.notna()
    if m.sum() < 8:
        return np.nan
    return x[m].rank().corr(y[m].rank())


def ols(y: np.ndarray, X: np.ndarray) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return beta


def design(d: pd.DataFrame, feature: str | None, weather: bool) -> tuple[np.ndarray, list[str]]:
    cols = ["t", "is_school_holiday", "is_public_holiday"]
    if weather:
        cols += ["temp_mean", "precip_sum_mm", "wind_max"]
    if feature:
        cols.append(feature)
    X = d[cols].astype(float)
    # standardise continuous columns so coefficients are "per 1 SD"
    for c in cols:
        if X[c].nunique() > 2:
            X[c] = (X[c] - X[c].mean()) / X[c].std()
    wd = pd.get_dummies(d["weekday"].astype(int), prefix="wd", drop_first=True).astype(float)
    X = pd.concat([pd.Series(1.0, index=d.index, name="const"), X, wd], axis=1)
    return X.to_numpy(), list(X.columns)


def block_boot(d: pd.DataFrame, outcome: str, feature: str | None, weather: bool) -> dict:
    cols_needed = [outcome, "temp_mean", "precip_sum_mm", "wind_max"] + ([feature] if feature else [])
    d = d.dropna(subset=cols_needed)
    X, names = design(d, feature, weather)
    y = d[outcome].to_numpy()
    target = names.index(feature) if feature else None
    est = ols(y, X)
    weeks = d["iso_week"].to_numpy()
    uniq = np.unique(weeks)
    idx_by_week = {w: np.flatnonzero(weeks == w) for w in uniq}
    draws = {n: [] for n in names}
    for _ in range(N_BOOT):
        pick = RNG.choice(uniq, size=len(uniq), replace=True)
        ii = np.concatenate([idx_by_week[w] for w in pick])
        b = ols(y[ii], X[ii])
        for k, n in enumerate(names):
            draws[n].append(b[k])
    res = {}
    for k, n in enumerate(names):
        lo, hi = np.percentile(draws[n], [2.5, 97.5])
        res[n] = (est[k], lo, hi)
    return {"n_days": len(d), "n_weeks": len(uniq), "coef": res, "target": feature}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(ROOT / "data" / "dataset.parquet"))
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)

    df = pd.read_parquet(args.dataset)
    print(f"{len(df):,} departures, {df['planned_when'].min()} -> {df['planned_when'].max()}")
    d = daily_table(df)
    # Days with very few logged departures are logger outages, not BVG behaviour.
    thin = d["n_departures"] < d["n_departures"].median() * 0.3
    print(f"{len(d)} days; dropping {int(thin.sum())} thin days (logger gaps)")
    d = d[~thin]
    d.to_csv(OUT / "daily.csv")

    # 1. Raw rank correlations, daily
    feats = ["temp_mean", "precip_sum_mm", "wind_max", "snow_any", "freezing_share", "t"] + \
            [c for c in ILLNESS + [f"{c}_lag1" for c in ILLNESS] if c in d]
    rows = [{"feature": f, **{o: spearman(d[f], d[o]) for o in OUTCOMES},
             "coverage": d[f].notna().mean()} for f in feats]
    corr = pd.DataFrame(rows).set_index("feature")
    corr.to_csv(OUT / "spearman_daily.csv")
    print("\n1) Spearman rank correlation with the daily outcome (no controls):")
    print(corr.round(2).to_string())

    # 2. Detrended: correlation of residuals after removing trend + weekday + holidays
    print("\n2) Same, after removing time trend, weekday and holidays from both sides:")
    base_cols = ["t", "is_school_holiday", "is_public_holiday"]
    def resid(s: pd.Series) -> pd.Series:
        m = s.notna()
        X, _ = design(d[m], None, weather=False)
        b = ols(s[m].to_numpy(), X)
        return pd.Series(s[m].to_numpy() - X @ b, index=s[m].index)
    rrows = []
    for f in feats:
        if f == "t":
            continue
        rf = resid(d[f])
        r = {"feature": f}
        for o in OUTCOMES:
            ro = resid(d[o])
            r[o] = spearman(rf, ro.reindex(rf.index))
        rrows.append(r)
    rcorr = pd.DataFrame(rrows).set_index("feature")
    rcorr.to_csv(OUT / "spearman_detrended.csv")
    print(rcorr.round(2).to_string())

    # 3. Regression with week-block bootstrap: each illness series added on top of
    #    trend + calendar + weather. Coefficient = change in outcome per 1 SD.
    print(f"\n3) Regression, 95 % CI from {N_BOOT} week-block bootstrap draws "
          f"(effect of +1 SD; CI excluding 0 = worth a closer look):")
    reg_rows = []
    for o in OUTCOMES:
        base = block_boot(d, o, None, weather=True)
        for w in ["temp_mean", "precip_sum_mm", "wind_max"]:
            e, lo, hi = base["coef"][w]
            reg_rows.append({"outcome": o, "feature": w, "coef": e, "lo": lo, "hi": hi,
                             "n_days": base["n_days"], "n_weeks": base["n_weeks"]})
        for f in [c for c in ILLNESS + [f"{c}_lag1" for c in ILLNESS] if c in d]:
            if d[f].notna().mean() < 0.6:
                continue
            r = block_boot(d, o, f, weather=True)
            e, lo, hi = r["coef"][f]
            reg_rows.append({"outcome": o, "feature": f, "coef": e, "lo": lo, "hi": hi,
                             "n_days": r["n_days"], "n_weeks": r["n_weeks"]})
    reg = pd.DataFrame(reg_rows)
    reg["excludes_0"] = (reg["lo"] > 0) | (reg["hi"] < 0)
    reg.to_csv(OUT / "regression_bootstrap.csv", index=False)
    for o in OUTCOMES:
        print(f"\n  {o}")
        sub = reg[reg["outcome"] == o].set_index("feature")[["coef", "lo", "hi", "excludes_0", "n_days", "n_weeks"]]
        print(sub.round(4).to_string())

    # 4. Weekly view for the plot / eyeballing
    wk = d.groupby("iso_week").agg(
        days=("cancel_rate", "size"), cancel_rate=("cancel_rate", "mean"),
        mean_delay_min=("mean_delay_min", "mean"), late5_rate=("late5_rate", "mean"),
        temp_mean=("temp_mean", "mean"),
        **{c: (c, "first") for c in ["are_berlin", "covid_7d_incidence_berlin", "ww_sarscov2"] if c in d})
    wk.to_csv(OUT / "weekly.csv")
    print("\n4) Weekly overview:")
    print(wk.round(3).to_string())

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, axes = plt.subplots(4, 1, figsize=(10, 9), sharex=True)
        x = d.index
        axes[0].plot(x, d["cancel_rate"] * 100, lw=1); axes[0].set_ylabel("cancelled %")
        axes[1].plot(x, d["mean_delay_min"], lw=1); axes[1].set_ylabel("mean delay min")
        axes[2].plot(x, d["temp_mean"], lw=1, color="tab:orange"); axes[2].set_ylabel("temp °C")
        ax2 = axes[2].twinx(); ax2.bar(x, d["precip_sum_mm"], color="tab:blue", alpha=.3); ax2.set_ylabel("rain mm")
        if "are_berlin" in d:
            axes[3].plot(x, d["are_berlin"], lw=1.5, color="tab:red"); axes[3].set_ylabel("ARE /100k (RKI)")
        for a in axes:
            a.grid(alpha=.3)
        fig.suptitle("BVG daily outcomes vs weather and respiratory illness (Berlin)")
        fig.tight_layout()
        fig.savefig(OUT / "overview.png", dpi=130)
        print(f"\nplot: {OUT / 'overview.png'}")
    except Exception as exc:
        print(f"(no plot: {exc})")


if __name__ == "__main__":
    main()
