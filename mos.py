"""MOS: XGBoost learns the error of the day-ahead NWP forecast (P6B).

Target = truth - NWP. Forecast = NWP + predicted error, floored at 0 and 0 at night.
Inputs: NWP value, clear-sky irradiance, hour (no day-of-year: one training year would let it memorise dates).
Train Feb-Dec 2024 (24 h-lead archive), test 2025. Default XGBoost settings, no tuning on 2025.
"""
import pandas as pd
from xgboost import XGBRegressor

from forecast import NWP, TRUTH, VARS, clear_sky
from fetch_nwp import ROOT

NWP_TRAIN = ROOT / "data" / "nwp_2024_hourly.csv"
OUT = ROOT / "data" / "mos_2025.csv"
TRAIN = slice("2024-02-01", "2024-12-31")
NWP_MAE = 523  # raw NWP daily POA MAE 2025 (data/mae_2025.csv); a win is under 500


def features(nwp: pd.Series, cs: pd.Series) -> pd.DataFrame:
    return pd.DataFrame({"nwp": nwp, "clearsky": cs, "hour": nwp.index.hour}, index=nwp.index)


def correct(nwp: pd.Series, err, night: pd.Series) -> pd.Series:
    return (nwp + err).clip(lower=0).mask(night, 0)


def daily_mae(pred: pd.Series, truth: pd.Series) -> float:
    d = pred.index.normalize()
    return (pred.groupby(d).sum() - truth.groupby(d).sum()).abs().mean()


def main() -> None:
    truth = pd.read_csv(TRUTH, index_col="time_utc", parse_dates=True)
    nwp = pd.concat([pd.read_csv(p, index_col="time_utc", parse_dates=True) for p in (NWP_TRAIN, NWP)])
    assert nwp.index.is_unique and nwp.index.is_monotonic_increasing
    cs = clear_sky(nwp.index)
    train, test = nwp.index.year == 2024, nwp.index.year == 2025
    assert nwp.index[train][0] == pd.Timestamp("2024-02-01") and train.sum() == 8040 and test.sum() == 8760

    f = pd.DataFrame(index=nwp.index[test])
    out = {}
    for v in VARS:
        X = features(nwp[v], cs[v])
        y = truth[v].loc[nwp.index] - nwp[v]
        assert not X.isna().any().any() and not y.isna().any()
        model = XGBRegressor(random_state=0).fit(X[train], y[train])
        night = cs.loc[test, "ghi"] <= 0
        err = pd.Series(model.predict(X[test]), index=f.index)
        # zero error must give back the NWP itself (outside night): the correction adds nothing by itself
        z = correct(nwp.loc[test, v], 0.0, night)
        assert z[~night].equals(nwp.loc[test, v][~night].clip(lower=0)), "zero error does not return NWP"
        f[f"truth_{v}"] = truth[v].loc[f.index]
        f[f"nwp_{v}"] = nwp.loc[test, v]
        f[f"mos_{v}"] = correct(nwp.loc[test, v], err, night)
    assert len(f) == 8760 and not f.isna().any().any()
    for v in VARS:
        print(f"{v}: daily MAE (Wh/m2) NWP {daily_mae(f[f'nwp_{v}'], f[f'truth_{v}']):.0f}  "
              f"MOS {daily_mae(f[f'mos_{v}'], f[f'truth_{v}']):.0f}")
    mos = daily_mae(f["mos_poa"], f["truth_poa"])
    print(f"POA: MOS {mos:.0f} vs NWP {NWP_MAE} (win bar 500):", "win" if mos < 500 else "no win")
    f.round(1).to_csv(OUT)
    print("saved:", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
