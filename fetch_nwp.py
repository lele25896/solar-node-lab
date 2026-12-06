"""Download the archived day-ahead weather forecast (NWP) for the test year once.

Open-Meteo Previous Runs API, ICON-EU (DWD, ~7 km, hourly, run every 3 h), pinned.
`_previous_day1` = value predicted 24 h before the hour it is for: the node decides
at midnight UTC, so it only uses runs from the day before (no hindsight).
Same tilt/azimuth and hour-ending UTC convention as the ERA5 truth from fetch_data.py.
"""
from pathlib import Path

import pandas as pd
import requests

from fetch_data import LAT, LON, TILT, AZIMUTH, clean

YEAR = 2025                      # test year
MODEL = "icon_eu"                # pinned: "best match" may switch models
URL = "https://previous-runs-api.open-meteo.com/v1/forecast"
ROOT = Path(__file__).parent
TRUTH = ROOT / "data" / "irradiance_hourly.csv"
OUT = ROOT / "data" / "nwp_hourly.csv"


def fetch(start: str = f"{YEAR}-01-01", end: str = f"{YEAR}-12-31") -> pd.DataFrame:
    params = {
        "latitude": LAT, "longitude": LON,
        "start_date": start, "end_date": end,
        "hourly": "shortwave_radiation_previous_day1,global_tilted_irradiance_previous_day1",
        "tilt": TILT, "azimuth": AZIMUTH,
        "models": MODEL,
        "timezone": "GMT",
    }
    r = requests.get(URL, params=params, timeout=120)
    r.raise_for_status()
    h = r.json()["hourly"]
    return pd.DataFrame({
        "time_utc": pd.to_datetime(h["time"]),
        "ghi": h["shortwave_radiation_previous_day1"],
        "poa": h["global_tilted_irradiance_previous_day1"],
    })


def self_check(nwp: pd.DataFrame, truth: pd.DataFrame) -> None:
    assert len(nwp) == 8760 and nwp.index.is_unique, f"{len(nwp)} rows, expected 8760"
    assert set(nwp.index.year) == {YEAR}
    assert not nwp.isna().any().any() and (nwp >= 0).all().all()
    assert nwp.index.equals(truth.index), "timestamps differ from the truth file"
    # A one-hour timestamp shift passes the row count; it shows up as a lagged correlation peak.
    corr = {s: nwp["poa"].corr(truth["poa"].shift(s)) for s in (-1, 0, 1)}
    print("POA correlation with ERA5 by shift (h):", {s: round(c, 3) for s, c in corr.items()})
    assert max(corr, key=corr.get) == 0, "best match is not at shift 0: timestamps misaligned"
    print("self-check passed:", len(nwp), "rows,", nwp.index[0], "->", nwp.index[-1])


def main() -> None:
    nwp = clean(fetch())  # same gap/negative rules as the truth (<= 2 h filled, longer stops)
    truth = pd.read_csv(TRUTH, index_col="time_utc", parse_dates=True).loc[str(YEAR)]
    self_check(nwp, truth)
    nwp.round(1).to_csv(OUT)
    print("saved:", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
