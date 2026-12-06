"""First look at the frost-alert rule (P6A). Prints numbers only, changes nothing.

Baseline: mean temperature per (month, day, hour) over 2015-2024.
Alert: |temp - baseline| > X, X = 99th percentile of |deviation| in that month, 2015-2024.
Frost event: temp < FROST_C (absolute), independent of the alert rule.
"""
from pathlib import Path

import pandas as pd

FROST_C = 2.0
PCT = 0.99
TRAIN, TEST = slice("2015", "2024"), "2025"

df = pd.read_csv(Path(__file__).parent / "data" / "temp_hourly.csv", index_col="time_utc", parse_dates=True)
key = [df.index.month, df.index.day, df.index.hour]
train = df.loc[TRAIN]
base = train.groupby([train.index.month, train.index.day, train.index.hour])["temp_c"]
print("years behind the 29 Feb baseline:", int(base.count().loc[(2, 29, 12)]), "(others: 10)")

mean = base.mean()
dev = df["temp_c"] - mean.reindex(pd.MultiIndex.from_arrays(key)).to_numpy()
dev_train, dev_test = dev.loc[TRAIN].abs(), dev.loc[TEST]
x = dev_train.groupby(dev_train.index.month).quantile(PCT)

test = df.loc[TEST].assign(dev=dev_test, month=df.loc[TEST].index.month)
test["alert"] = test["dev"].abs() > test["month"].map(x)
test["frost"] = test["temp_c"] < FROST_C
test["frost_alert"] = test["frost"] & test["alert"]
out = pd.DataFrame({
    "X degC": x.round(2),
    "alert_h": test.groupby("month")["alert"].sum(),
    "frost_h": test.groupby("month")["frost"].sum(),
    "frost_and_alert_h": test.groupby("month")["frost_alert"].sum(),
})
print(out.to_string())
print("2025 totals: alert hours", int(test["alert"].sum()), "| frost hours", int(test["frost"].sum()),
      "| frost hours that also alert", int(test["frost_alert"].sum()))
print("lowest 2025 temperature:", test["temp_c"].min(), "degC; hours of 2015-2024 below", FROST_C, "degC:",
      int((train["temp_c"] < FROST_C).sum()))
