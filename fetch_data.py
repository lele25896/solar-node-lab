"""Download hourly irradiance for Siracusa once and cache it in data/.

The app never calls the network: this script runs once, its CSV is committed.
Source: Open-Meteo archive, ERA5 reanalysis (same provider as the NWP line in P2).
Each value is the mean of the hour ending at time_utc.
"""
from pathlib import Path
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import requests

LAT, LON = 37.08, 15.29          # Siracusa
TILT = 52                        # latitude + 15 deg: favours winter, when the node is at risk
AZIMUTH = 0                      # Open-Meteo convention: 0 = south
YEARS = range(2015, 2026)        # train 2015-2024, test 2025
MAX_GAP_H = 2                    # longer gaps stop the script instead of being invented

URL = "https://archive-api.open-meteo.com/v1/archive"
ROOT = Path(__file__).parent
OUT = ROOT / "data" / "irradiance_hourly.csv"
FIG = ROOT / "figures" / "p1_weeks.png"


def fetch_year(year: int) -> pd.DataFrame:
    params = {
        "latitude": LAT, "longitude": LON,
        "start_date": f"{year}-01-01", "end_date": f"{year}-12-31",
        "hourly": "shortwave_radiation,global_tilted_irradiance",
        "tilt": TILT, "azimuth": AZIMUTH,
        "models": "era5",            # pinned: "best match" may switch models across years
        "timezone": "GMT",
    }
    r = requests.get(URL, params=params, timeout=60)
    r.raise_for_status()
    h = r.json()["hourly"]
    return pd.DataFrame({
        "time_utc": pd.to_datetime(h["time"]),
        "ghi": h["shortwave_radiation"],
        "poa": h["global_tilted_irradiance"],
    })


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.set_index("time_utc").sort_index()
    df = df[~df.index.duplicated()]
    full = pd.date_range(df.index[0], df.index[-1], freq="h")
    df = df.reindex(full).astype(float)  # missing hours become NaN rows, grid stays regular

    for col in ["ghi", "poa"]:
        na = df[col].isna()
        run_id = (na != na.shift()).cumsum()
        run_len = na.groupby(run_id).transform("sum")
        long_gaps = df.index[na & (run_len > MAX_GAP_H)]
        if len(long_gaps):
            raise SystemExit(f"{col}: gaps longer than {MAX_GAP_H} h, first at {long_gaps[0]} "
                             f"({len(long_gaps)} hours). Not filling them.")
        print(f"{col}: {int(na.sum())} missing hours, all <= {MAX_GAP_H} h, interpolated")
        df[col] = df[col].interpolate(limit=MAX_GAP_H, limit_area="inside")

    df = df.clip(lower=0)  # no negative energy at night
    df.index.name = "time_utc"
    return df


def self_check(df: pd.DataFrame) -> None:
    assert df.index.is_monotonic_increasing and df.index.is_unique
    assert (df.index.to_series().diff().dropna() == pd.Timedelta("1h")).all(), "hourly grid broken"
    assert not df.isna().any().any(), "NaN left after filling"
    assert (df >= 0).all().all()
    for year, n in df.groupby(df.index.year).size().items():
        expected = 8784 if pd.Timestamp(year=year, month=12, day=31).dayofyear == 366 else 8760
        assert n == expected, f"{year}: {n} rows, expected {expected}"
    assert set(df.index.year) == set(YEARS)
    print("self-check passed:", len(df), "rows,", df.index[0], "->", df.index[-1])


def plot_weeks(df: pd.DataFrame) -> None:
    # Same month for both weeks, so clouds are not confused with short winter days.
    daily = df.loc["2025-01-01":"2025-01-31 23:00", "poa"].resample("D").sum()
    weekly = daily.rolling(7).sum().dropna()  # whole UTC days, labelled by the last day
    picks = {"Settimana più soleggiata": weekly.idxmax(), "Settimana più nuvolosa": weekly.idxmin()}
    fig, axes = plt.subplots(2, 1, figsize=(10, 6), sharey=True)
    for ax, (label, last_day) in zip(axes, picks.items()):
        week = df.loc[last_day - pd.Timedelta(days=6):last_day + pd.Timedelta(hours=23)]
        ax.plot(week.index, week["poa"], label="POA (52°, sud)")
        ax.plot(week.index, week["ghi"], label="GHI (orizzontale)")
        ax.set_title(f"{label}, gennaio 2025 (UTC)")
        ax.set_ylabel("W/m²")
        ax.legend(loc="upper right")
    fig.tight_layout()
    FIG.parent.mkdir(exist_ok=True)
    fig.savefig(FIG, dpi=120)
    print("figure:", FIG.relative_to(ROOT))


def main() -> None:
    parts = []
    for year in YEARS:
        parts.append(fetch_year(year))
        print("fetched", year)
        time.sleep(1)  # gentle on the free API
    df = clean(pd.concat(parts, ignore_index=True))
    self_check(df)
    OUT.parent.mkdir(exist_ok=True)
    df.round(1).to_csv(OUT)
    print("saved:", OUT.relative_to(ROOT))
    plot_weeks(df)


if __name__ == "__main__":
    main()
