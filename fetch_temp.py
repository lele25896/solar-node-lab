"""Download hourly 2 m air temperature for Siracusa once and cache it in data/.

For the frost-alert extension (P6A). Source: Open-Meteo archive, ERA5 reanalysis, pinned
(same provider, location and UTC grid as fetch_data.py). temperature_2m is a value at the
timestamp, not an hour-ending mean like the irradiance (convention not verified here;
a half-hour offset does not matter for a threshold in degC).
"""
from pathlib import Path
import time

import pandas as pd
import requests

from fetch_data import LAT, LON, YEARS, MAX_GAP_H

URL = "https://archive-api.open-meteo.com/v1/archive"
ROOT = Path(__file__).parent
TRUTH = ROOT / "data" / "irradiance_hourly.csv"
OUT = ROOT / "data" / "temp_hourly.csv"


def fetch_year(year: int) -> pd.DataFrame:
    params = {
        "latitude": LAT, "longitude": LON,
        "start_date": f"{year}-01-01", "end_date": f"{year}-12-31",
        "hourly": "temperature_2m",
        "models": "era5",            # pinned, as in fetch_data.py
        "timezone": "GMT",
    }
    r = requests.get(URL, params=params, timeout=60)
    r.raise_for_status()
    h = r.json()["hourly"]
    return pd.DataFrame({"time_utc": pd.to_datetime(h["time"]), "temp_c": h["temperature_2m"]})


def clean(df: pd.DataFrame) -> pd.DataFrame:
    # fetch_data.clean is not reused: it clips below 0, and temperature goes below 0.
    df = df.set_index("time_utc").sort_index()
    df = df[~df.index.duplicated()]
    df = df.reindex(pd.date_range(df.index[0], df.index[-1], freq="h")).astype(float)
    na = df["temp_c"].isna()
    run_len = na.groupby((na != na.shift()).cumsum()).transform("sum")
    if (na & (run_len > MAX_GAP_H)).any():
        raise SystemExit(f"temp_c: gaps longer than {MAX_GAP_H} h. Not filling them.")
    print(f"temp_c: {int(na.sum())} missing hours, all <= {MAX_GAP_H} h, interpolated")
    df["temp_c"] = df["temp_c"].interpolate(limit=MAX_GAP_H, limit_area="inside")
    df.index.name = "time_utc"
    return df


def self_check(df: pd.DataFrame, truth: pd.DataFrame) -> None:
    assert not df.isna().any().any(), "NaN left after filling"
    assert df.index.equals(truth.index), "timestamps differ from the irradiance file"
    assert df["temp_c"].between(-30, 55).all(), "temperature out of a plausible range for Sicily"
    assert set(df.index.year) == set(YEARS)
    print("self-check passed:", len(df), "rows,", df.index[0], "->", df.index[-1])


def main() -> None:
    parts = []
    for year in YEARS:
        parts.append(fetch_year(year))
        print("fetched", year)
        time.sleep(1)  # gentle on the free API
    df = clean(pd.concat(parts, ignore_index=True))
    truth = pd.read_csv(TRUTH, index_col="time_utc", parse_dates=True)
    self_check(df, truth)
    OUT.parent.mkdir(exist_ok=True)
    df.round(1).to_csv(OUT)
    print("saved:", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
