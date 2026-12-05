"""Day-ahead forecasts of hourly sun for 2025 and their errors against the ERA5 truth.

Each forecast for day D uses only what is known at midnight before D starts.
Lines: persistence (D = D-1), XGBoost (history-only features), NWP (fetch_nwp.py).
The oracle is the truth itself: MAE 0 by construction, so it is not in the table;
it is the ceiling in the simulator (P4).
"""
from pathlib import Path

import pandas as pd
import pvlib
from xgboost import XGBRegressor

from fetch_data import LAT, LON, TILT

TEST_YEAR = 2025
ALTITUDE_M = 20                  # Siracusa, approximate; only affects clear-sky slightly
ROOT = Path(__file__).parent
TRUTH = ROOT / "data" / "irradiance_hourly.csv"
NWP = ROOT / "data" / "nwp_hourly.csv"
OUT = ROOT / "data" / "forecasts_2025.csv"
MAE_OUT = ROOT / "data" / "mae_2025.csv"
VARS = ["poa", "ghi"]


def clear_sky(index: pd.DatetimeIndex) -> pd.DataFrame:
    # Values are hour-ending means, so the sun is evaluated at the middle of the hour.
    mid = (index - pd.Timedelta("30min")).tz_localize("UTC")
    site = pvlib.location.Location(LAT, LON, tz="UTC", altitude=ALTITUDE_M)
    cs = site.get_clearsky(mid)  # Ineichen, climatological turbidity
    sun = site.get_solarposition(mid)
    poa = pvlib.irradiance.get_total_irradiance(
        TILT, 180, sun["apparent_zenith"], sun["azimuth"],  # pvlib: 180 = south
        cs["dni"], cs["ghi"], cs["dhi"])["poa_global"]
    return pd.DataFrame({"ghi": cs["ghi"].to_numpy(), "poa": poa.fillna(0).clip(lower=0).to_numpy()},
                        index=index)


def features(s: pd.Series, cs: pd.Series) -> pd.DataFrame:
    """Inputs for every hour of day D, built only from days before D."""
    day = s.index.normalize()
    yday_total = s.groupby(day).sum().shift(1)  # whole previous UTC day, one value per day
    return pd.DataFrame({
        "hour": s.index.hour,
        "doy": s.index.dayofyear,
        "clearsky": cs,
        "lag24": s.shift(24),
        "lag48": s.shift(48),
        "yday_total": yday_total.reindex(day).to_numpy(),
    }, index=s.index)


def leak_check(s: pd.Series, cs: pd.Series) -> None:
    """Change one day's truth: that day's features must not move, the next two days' must."""
    d = pd.Timestamp(f"{TEST_YEAR}-06-15")
    s2 = s.copy()
    s2.loc[d:d + pd.Timedelta("23h")] = 9999
    a, b = features(s, cs), features(s2, cs)
    one = pd.Timedelta("1D")
    assert a.loc[d:d + pd.Timedelta("23h")].equals(b.loc[d:d + pd.Timedelta("23h")]), "day D uses its own truth"
    nxt = slice(d + one, d + one + pd.Timedelta("23h"))
    assert (a.loc[nxt, "yday_total"] != b.loc[nxt, "yday_total"]).all()
    assert (a.loc[nxt, "lag24"] != b.loc[nxt, "lag24"]).any()
    nxt2 = slice(d + 2 * one, d + 2 * one + pd.Timedelta("23h"))
    assert (a.loc[nxt2, "lag48"] != b.loc[nxt2, "lag48"]).any()
    print(f"leak check passed ({s.name}): day D features unchanged, D+1 and D+2 react")


def xgb_forecast(s: pd.Series, cs: pd.Series, test: pd.Series) -> pd.Series:
    X = features(s, cs)
    train = (X.index.year < TEST_YEAR) & X.notna().all(axis=1)
    model = XGBRegressor(random_state=0)  # library defaults, no tuning: tuning on 2025 would leak the test year
    model.fit(X[train], s[train])
    return pd.Series(model.predict(X[test]), index=X.index[test])


def mae_table(f: pd.DataFrame) -> pd.DataFrame:
    day_mask = f["clearsky_ghi"] > 0  # night = sun below horizon; set by geometry, not by any forecast
    daily = f.groupby(f.index.normalize()).sum()  # W/m2 hourly means -> Wh/m2 per day
    rows = {}
    for m in ["persistence", "xgb", "nwp"]:
        r = {}
        for v in VARS:
            r[f"hourly_{v}"] = (f.loc[day_mask, f"{m}_{v}"] - f.loc[day_mask, f"truth_{v}"]).abs().mean()
            r[f"daily_{v}"] = (daily[f"{m}_{v}"] - daily[f"truth_{v}"]).abs().mean()
        rows[m] = r
    t = pd.DataFrame(rows).T
    t["skill_daily_poa"] = 1 - t["daily_poa"] / t.loc["persistence", "daily_poa"]
    return t


def main() -> None:
    truth = pd.read_csv(TRUTH, index_col="time_utc", parse_dates=True)
    nwp = pd.read_csv(NWP, index_col="time_utc", parse_dates=True)
    cs = clear_sky(truth.index)
    test = truth.index.year == TEST_YEAR
    night = cs.loc[test, "ghi"] <= 0

    f = pd.DataFrame(index=truth.index[test])
    f["clearsky_ghi"] = cs.loc[test, "ghi"]
    for v in VARS:
        s = truth[v].rename(v)
        leak_check(s, cs[v])
        f[f"truth_{v}"] = s[test]
        f[f"persistence_{v}"] = s.shift(24)[test]
        f[f"xgb_{v}"] = xgb_forecast(s, cs[v], test).clip(lower=0).mask(night, 0)
        f[f"nwp_{v}"] = nwp[v]

    assert len(f) == 8760 and not f.isna().any().any(), "forecast table incomplete"
    t = mae_table(f)
    assert (t.drop(columns="skill_daily_poa") > 0).all().all(), "zero MAE: a forecast is copying the truth"
    f.round(1).to_csv(OUT)
    t.round(3).to_csv(MAE_OUT)
    print("hourly MAE: W/m2, daylight hours only. daily MAE: Wh/m2 per day.")
    print(t.round(2).to_string())
    print("saved:", OUT.relative_to(ROOT), MAE_OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
