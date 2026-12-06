"""Download the archived day-ahead forecast for the MOS training period (P6B), once.

Same source and convention as fetch_nwp.py. The 24 h-lead archive starts late Jan 2024
(Jan 1-28 had only 228 of 672 hours), so training starts on 2024-02-01 and runs to 2024-12-31.
"""
import pandas as pd

from fetch_data import clean
from fetch_nwp import ROOT, TRUTH, fetch

START, END = "2024-02-01", "2024-12-31"
OUT = ROOT / "data" / "nwp_2024_hourly.csv"


def self_check(nwp: pd.DataFrame, truth: pd.DataFrame) -> None:
    assert len(nwp) == 335 * 24 and nwp.index.is_unique, f"{len(nwp)} rows, expected 8040"
    assert not nwp.isna().any().any() and (nwp >= 0).all().all()
    assert nwp.index.equals(truth.index), "timestamps differ from the truth file"
    corr = {s: nwp["poa"].corr(truth["poa"].shift(s)) for s in (-1, 0, 1)}
    print("POA correlation with ERA5 by shift (h):", {s: round(c, 3) for s, c in corr.items()})
    assert max(corr, key=corr.get) == 0, "best match is not at shift 0: timestamps misaligned"
    print("self-check passed:", len(nwp), "rows,", nwp.index[0], "->", nwp.index[-1])


def main() -> None:
    nwp = clean(fetch(START, END))
    truth = pd.read_csv(TRUTH, index_col="time_utc", parse_dates=True).loc[START:END]
    self_check(nwp, truth)
    nwp.round(1).to_csv(OUT)
    print("saved:", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
