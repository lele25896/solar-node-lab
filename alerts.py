"""Wind-gust alerts for the node (P6A): episodes, and a check run on 2015-2025.

Alert rule (absolute): gust above GUST_KMH. One alert per episode; an episode ends after
CALM_H hours at or below the limit. Alerts are the events, so there is no detection score:
what is measured is how many alerts get sent, held or dropped, the delay, and the cost.
"""
from pathlib import Path

import pandas as pd

from simulate import ALERT_WH, BATTERY_WH, PANEL_W, TRUTH, fixed_interval, simulate

GUST_KMH = 60    # what a small panel on a mast can take (assumption: no datasheet source yet)
CALM_H = 3
ROOT = Path(__file__).parent
WIND = ROOT / "data" / "wind_hourly.csv"


def episodes(gust: pd.Series) -> dict:
    """start = first hour of each episode, high = gust above the limit (bool arrays, one per hour)."""
    high = gust > GUST_KMH
    calm_before = ~high.shift(1, fill_value=False).rolling(CALM_H, min_periods=1).max().astype(bool)
    return dict(start=(high & calm_before).to_numpy(), high=high.to_numpy())


def self_check(a: dict, m: dict, index: pd.DatetimeIndex) -> None:
    assert a["start"].sum() == m["alerts_episodes"], "episode count differs from the mask"
    assert m["alerts_sent"] + m["alerts_dropped"] == m["alerts_episodes"], "sent + dropped != episodes"
    assert not (a["start"] & ~a["high"]).any(), "an episode starts on a calm hour"
    assert 0 <= m["alerts_late"] <= m["alerts_sent"]
    s = pd.Series(a["start"], index)
    assert (s.groupby(s.index.year).sum() > 0).all(), "a year without any episode: check the data"


def toy_check() -> None:
    # highs at 0 and 2 (one calm hour between: same episode); 3 calm hours (3-5); high at 6 starts a new one
    g = pd.Series([70, 50, 70, 50, 50, 50, 70, 70], index=pd.date_range("2025-01-01", periods=8, freq="h"))
    e = episodes(g)
    assert e["start"].tolist() == [True, False, False, False, False, False, True, False], e["start"]
    g2 = g.copy(); g2.iloc[5] = 70  # only 2 calm hours (3, 4) before the high at 5: still the same episode
    assert episodes(g2)["start"].sum() == 1


def main() -> None:
    toy_check()
    gust = pd.read_csv(WIND, index_col="time_utc", parse_dates=True)["gust_kmh"]
    sun = pd.read_csv(TRUTH, index_col="time_utc", parse_dates=True)["poa"]
    assert gust.index.equals(sun.index)
    a = episodes(gust)
    starts = pd.Series(a["start"], gust.index)
    print("episodes per year:", starts.groupby(starts.index.year).sum().to_dict())
    print("alert energy:", round(ALERT_WH, 5), "Wh")

    train = sun[sun.index.year < 2025]
    iv = fixed_interval(train)
    rows = {}
    for name, kw in [("fixed", dict(fixed=iv)), ("oracle", dict(forecast=sun))]:
        base = simulate(sun, panel_w=PANEL_W, cap=BATTERY_WH, **kw)["metrics"]
        r = simulate(sun, panel_w=PANEL_W, cap=BATTERY_WH, alerts=a, **kw)["metrics"]
        self_check(a, r, gust.index)
        rows[name] = {"offline_h": r["offline_h"], "offline_h_no_alerts": base["offline_h"], "readings": r["readings"],
                      "episodes": r["alerts_episodes"], "sent": r["alerts_sent"], "late": r["alerts_late"],
                      "dropped": r["alerts_dropped"], "delay_h": r["alert_delay_h"],
                      "readings_cost_vs_no_alerts": base["readings"] - r["readings"]}
    print(f"\n2015-2025 (truth as sun, fixed = {iv} min, panel {PANEL_W} W, battery {BATTERY_WH} Wh)")
    print(pd.DataFrame(rows).T.to_string())


if __name__ == "__main__":
    main()
