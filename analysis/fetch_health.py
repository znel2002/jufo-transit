"""Fetch RKI respiratory-illness data for Berlin and reduce it to one weekly table.

WHY: the hypothesis from the SFZ call (Dr. Schütze, 15 Dec 2026) is that BVG runs
fewer vehicles during infection waves because it has too few spare drivers. Weather
was already a feature; this adds the illness side so both can be tested together.

Like the DWD weather, this is fetched on demand at analysis time, not logged: the
RKI publishes full histories and revises them, so any past week can be fetched again.
Each run keeps a dated copy of the raw files plus the source commit SHAs, because
the RKI corrects past weeks and the write-up must say which version was used.

Sources (all robert-koch-institut on GitHub, CC BY 4.0, checked 15 Dec 2026):

    series                    file                                   Berlin?   step
    ARE-Konsultationsinzidenz  ARE-Konsultationsinzidenz.tsv           yes      week
        doctor visits for acute respiratory illness per 100,000
    Influenzafaelle            IfSG_Influenzafaelle.tsv                yes      week
        lab-confirmed flu cases (notifiable)
    RSV-Faelle                 IfSG_RSVfaelle.tsv                      yes      week
    COVID-19 7-Tage-Inzidenz   COVID-19-Faelle_7-Tage-Inzidenz_Bundeslaender.csv
                                                                       yes      day -> week mean
    AMELAG Abwasser            amelag_einzelstandorte.tsv              3 plants day -> week mean
        virus load in wastewater: Ruhleben, Schönerlinde, Waßmannsdorf,
        weighted by the population each plant serves
    GrippeWeb                  GrippeWeb_Daten_des_Wochenberichts.tsv  "Osten"  week
        self-reported ARE/ILI; finest region is eastern Germany
    SARI-Hospitalisierung      SARI-Hospitalisierungsinzidenz.tsv      national week
        hospital admissions for severe respiratory illness

Usage:
    python analysis/fetch_health.py --check     # download, summarise, write nothing
    python analysis/fetch_health.py             # write data/health/*.csv
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data" / "health"
WEEKLY_CSV = OUT_DIR / "health_weekly_berlin.csv"
WASTEWATER_CSV = OUT_DIR / "wastewater_daily_berlin.csv"

RAW = "https://raw.githubusercontent.com/robert-koch-institut/{repo}/main/{file}"
API = "https://api.github.com/repos/robert-koch-institut/{repo}/commits/main"

SOURCES = {
    "are":      ("ARE-Konsultationsinzidenz", "ARE-Konsultationsinzidenz.tsv"),
    "flu":      ("Influenzafaelle_in_Deutschland", "IfSG_Influenzafaelle.tsv"),
    "rsv":      ("Respiratorische_Synzytialvirusfaelle_in_Deutschland", "IfSG_RSVfaelle.tsv"),
    "covid":    ("COVID-19_7-Tage-Inzidenz_in_Deutschland",
                 "COVID-19-Faelle_7-Tage-Inzidenz_Bundeslaender.csv"),
    "amelag":   ("Abwassersurveillance_AMELAG", "amelag_einzelstandorte.tsv"),
    "grippeweb": ("GrippeWeb_Daten_des_Wochenberichts", "GrippeWeb_Daten_des_Wochenberichts.tsv"),
    "sari":     ("SARI-Hospitalisierungsinzidenz", "SARI-Hospitalisierungsinzidenz.tsv"),
}

BERLIN_ID = 11
# Working-age groups are kept next to the total: the hypothesis is about drivers.
ARE_AGES = {"00+": "are_berlin", "15-34": "are_berlin_15_34", "35-59": "are_berlin_35_59"}
WASTEWATER_TYPES = {"SARS-CoV-2": "ww_sarscov2", "Influenza A+B": "ww_influenza",
                    "RSV A/B": "ww_rsv"}


def _get(url: str, timeout: int = 180) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "jufo-transit-analysis"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _commit_sha(repo: str) -> str:
    try:
        return json.loads(_get(API.format(repo=repo), timeout=30))["sha"]
    except Exception as exc:  # provenance is nice to have, never a reason to fail
        return f"unknown ({type(exc).__name__})"


def download(raw_dir: Path | None) -> tuple[dict[str, pd.DataFrame], dict[str, dict]]:
    frames, meta = {}, {}
    for key, (repo, fname) in SOURCES.items():
        url = RAW.format(repo=repo, file=fname)
        try:
            blob = _get(url)
        except Exception as exc:
            print(f"  ! {key}: {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        if raw_dir:
            (raw_dir / fname).write_bytes(blob)
        sep = "," if fname.endswith(".csv") else "\t"
        df = pd.read_csv(io.BytesIO(blob), sep=sep, encoding="utf-8-sig",
                         dtype=str, keep_default_na=False)
        frames[key] = df
        meta[key] = {"repo": repo, "file": fname, "url": url,
                     "commit": _commit_sha(repo), "rows": len(df)}
        print(f"  {key:10} {len(df):>9,} rows  {fname}")
    return frames, meta


def _num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def _iso_week(d: pd.Series) -> pd.Series:
    iso = pd.to_datetime(d).dt.isocalendar()
    return iso["year"].astype(str) + "-W" + iso["week"].astype(int).map("{:02d}".format)


def weekly_table(f: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """One row per ISO week ("2026-W49"), one column per series."""
    cols: list[pd.Series] = []

    if "are" in f:
        a = f["are"]
        a = a[_num(a["Bundesland_ID"]) == BERLIN_ID]
        for age, name in ARE_AGES.items():
            s = a[a["Altersgruppe"] == age].set_index("Kalenderwoche")["ARE_Konsultationsinzidenz"]
            cols.append(_num(s).rename(name))

    for key, prefix in (("flu", "flu"), ("rsv", "rsv")):
        if key in f:
            d = f[key]
            d = d[(_num(d["Region_Id"]) == BERLIN_ID) & (d["Altersgruppe"] == "00+")]
            d = d.set_index("Meldewoche")
            cols.append(_num(d["Fallzahl"]).rename(f"{prefix}_cases_berlin"))
            cols.append(_num(d["Inzidenz"]).rename(f"{prefix}_incidence_berlin"))

    if "covid" in f:
        c = f["covid"]
        c = c[(_num(c["Bundesland_id"]) == BERLIN_ID) & (c["Altersgruppe"] == "00+")].copy()
        c["week"] = _iso_week(c["Meldedatum"])
        cols.append(_num(c["Inzidenz_7-Tage"]).groupby(c["week"]).mean()
                    .rename("covid_7d_incidence_berlin"))

    wastewater_daily = pd.DataFrame()
    if "amelag" in f:
        w = f["amelag"]
        w = w[(w["bundesland"] == "BE") & w["typ"].isin(WASTEWATER_TYPES)].copy()
        w["load"] = _num(w["viruslast_normalisiert"])
        w["pop"] = _num(w["einwohner"])
        w = w.dropna(subset=["load", "pop"])
        # Population-weighted mean over the plants that reported on that day.
        w["wl"] = w["load"] * w["pop"]
        daily = (w.groupby(["datum", "typ"])[["wl", "pop"]].sum()
                 .assign(load=lambda x: x["wl"] / x["pop"])["load"]
                 .unstack("typ").rename(columns=WASTEWATER_TYPES))
        daily.index.name = "date"
        wastewater_daily = daily.sort_index()
        wk = daily.groupby(_iso_week(pd.Series(daily.index, index=daily.index))).mean()
        for c in wk.columns:
            cols.append(wk[c])

    if "grippeweb" in f:
        g = f["grippeweb"]
        g = g[(g["Region"] == "Osten") & (g["Altersgruppe"] == "00+")]
        for ill in ("ARE", "ILI"):
            s = g[g["Erkrankung"] == ill].set_index("Kalenderwoche")["Inzidenz"]
            cols.append(_num(s).rename(f"grippeweb_{ill.lower()}_osten"))

    if "sari" in f:
        s = f["sari"]
        s = s[(s["Altersgruppe"] == "00+") & (s["SARI"] == "Gesamt")]
        cols.append(_num(s.set_index("Kalenderwoche")["Hospitalisierungsinzidenz"])
                    .rename("sari_national"))

    weekly = pd.concat(cols, axis=1).sort_index()
    weekly.index.name = "iso_week"
    return weekly, wastewater_daily


def fetch(write: bool = True) -> pd.DataFrame:
    today = date.today().isoformat()
    raw_dir = OUT_DIR / "raw" / today if write else None
    if raw_dir:
        raw_dir.mkdir(parents=True, exist_ok=True)
    frames, meta = download(raw_dir)
    weekly, ww = weekly_table(frames)
    if write:
        weekly.to_csv(WEEKLY_CSV)
        ww.to_csv(WASTEWATER_CSV)
        (raw_dir / "sources.json").write_text(json.dumps(
            {"fetched": today, "sources": meta}, indent=2, ensure_ascii=False))
    return weekly


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="download and summarise only")
    args = ap.parse_args()

    print("RKI respiratory-illness data, Berlin")
    weekly = fetch(write=not args.check)
    if weekly.empty:
        print("no data", file=sys.stderr)
        return 1
    recent = weekly.loc["2026-W32":]
    print(f"\n{len(weekly)} weeks ({weekly.index[0]} -> {weekly.index[-1]}), "
          f"{weekly.shape[1]} series")
    print("\ncoverage since the logger started (2026-W32):")
    print(recent.notna().mean().map("{:.0%}".format).to_string())
    print("\nlast 4 weeks:")
    print(weekly.tail(4).T.round(1).to_string())
    if not args.check:
        print(f"\nwrote {WEEKLY_CSV.relative_to(ROOT)} and {WASTEWATER_CSV.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
