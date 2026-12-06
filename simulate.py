"""Hourly energy simulation of an illustrative solar sensor node through 2025, one run per policy.

sun -> panel -> battery -> load. Each midnight a policy picks the sampling interval
(5, 15 or 60 min) for the day from a forecast of the day's sun. Not ArchMesh: defaults
from public datasheets, shrunk so the year contains days the node cannot afford.
"""
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).parent
TRUTH = ROOT / "data" / "irradiance_hourly.csv"
FORECASTS = ROOT / "data" / "forecasts_2025.csv"
OUT = ROOT / "data" / "sim_2025.csv"

# Node (sources: ESP32 Series Datasheet v5.3; Globalstar STX3 sales sheet 8545-0213-01 R-5
# and preliminary user manual 2013)
V = 3.3                      # supply, V
READ_A, READ_S = 0.030, 3    # ESP32 awake, radio off (~20-68 mA in datasheet); seconds per reading (assumed)
TX_A = 0.390                 # STX3 transmit current, typical
BURST_S = 1                  # seconds per on-air burst: NOT in the datasheets, assumed
MSG_BYTES, REPEATS = 9, 3    # STX3: 9-byte on-air messages, each sent 3 times by default
READING_BYTES = 2
SLEEP_A = 10e-6 + 7e-6       # ESP32 deep sleep + STX3 sleep
ALERT_WH = V * TX_A * BURST_S * REPEATS / 3600  # one early alert: one 9-byte message, sent REPEATS times (P6A)

PANEL_W = 0.05               # default; shrunk on purpose: margin ~2x on a median day
BATTERY_WH = 0.1             # default; ~1 day of 5-min sampling
LOSSES = 0.8
RESERVE_WH = 0.01            # midnight to dawn (~7 h) at the 60-min rate
INTERVALS = (5, 15, 60)      # tried in this order: most readings first


def hourly_load(interval: int, load_x: float = 1.0) -> tuple[float, int, int]:
    """Wh per hour, readings per hour, on-air bursts per hour (hourly batch). load_x scales all consumption."""
    readings = 60 // interval
    bursts = ceil(readings * READING_BYTES / MSG_BYTES) * REPEATS
    wh = V * (READ_A * READ_S * readings + TX_A * BURST_S * bursts) / 3600 + V * SLEEP_A
    return wh * load_x, readings, bursts


def step(b: float, sun: float, load: float, panel_w: float, cap: float):
    """One hour: charge, spill above capacity, then run the load. Returns battery, consumed, wasted, offline."""
    b += panel_w * sun / 1000 * LOSSES
    wasted = max(0.0, b - cap)
    b -= wasted
    if b >= load:
        return b - load, load, wasted, False
    return 0.0, b, wasted, True  # cannot cover the hour: readings lost, uses what is left


def run_day(b: float, sun_day, interval: int, panel_w: float, cap: float, load_x: float = 1.0) -> tuple[list[float], bool]:
    """Battery after each hour, and whether any hour went offline."""
    load = hourly_load(interval, load_x)[0]
    path, any_off = [], False
    for s in sun_day:
        b, _, _, off = step(b, s, load, panel_w, cap)
        path.append(b)
        any_off |= off
    return path, any_off


def choose(b: float, forecast_day, panel_w: float, cap: float, load_x: float = 1.0) -> tuple[int, list[float]]:
    """Most readings whose forecast day, simulated hour by hour, never empties and ends at or above the reserve."""
    for iv in INTERVALS:
        plan, any_off = run_day(b, forecast_day, iv, panel_w, cap, load_x)
        if not any_off and plan[-1] >= RESERVE_WH:  # end-only check let plans go empty before dawn
            return iv, plan
    return INTERVALS[-1], plan


def simulate(sun, forecast=None, panel_w=PANEL_W, cap=BATTERY_WH, fixed=None, load_x=1.0, alerts=None) -> dict:
    """Run the node hour by hour. `forecast` drives the daily choice; `fixed` forces one interval.

    P6A, off by default: `alerts` = dict(start, high), bool per hour (first hour of each gust
    episode, gust above the limit). An alert is sent if, after the hour's load and the alert, the
    battery is still at or above the reserve; otherwise it is held, sent later while the gust stays
    high, and dropped when it does not. The daily policy does not plan for alerts.
    """
    sun = np.asarray(sun, dtype=float)
    days = len(sun) // 24
    assert len(sun) == days * 24, "whole UTC days only"
    b = cap  # start full
    battery, planned, intervals = [], [], []
    m = dict(offline_h=0, readings=0, transmissions=0, wasted_wh=0.0, consumed_wh=0.0, harvest_wh=0.0,
             alerts_episodes=0, alerts_sent=0, alerts_late=0, alerts_dropped=0, alert_delay_h=0)
    pending = None  # hour index of a held alert
    for d in range(days):
        sun_day = sun[d * 24:(d + 1) * 24]
        if fixed:
            iv, plan = fixed, [np.nan] * 24
        else:
            iv, plan = choose(b, np.asarray(forecast, dtype=float)[d * 24:(d + 1) * 24], panel_w, cap, load_x)
        load, n_read, n_tx = hourly_load(iv, load_x)
        for h, s in enumerate(sun_day):
            m["harvest_wh"] += panel_w * s / 1000 * LOSSES
            extra = 0.0
            if alerts is not None:
                i = d * 24 + h
                if alerts["start"][i]:
                    m["alerts_episodes"] += 1
                    pending = i
                elif pending is not None and not alerts["high"][i]:
                    m["alerts_dropped"] += 1
                    pending = None
                if pending is not None:
                    charged = min(cap, b + panel_w * s / 1000 * LOSSES)
                    cost = ALERT_WH * load_x
                    if charged - load - cost >= RESERVE_WH:  # the alert never eats into the night reserve
                        extra = cost
                        m["alerts_sent"] += 1
                        m["alerts_late"] += i > pending
                        m["alert_delay_h"] += i - pending
                        pending = None
            b, used, wasted, off = step(b, s, load + extra, panel_w, cap)
            m["consumed_wh"] += used
            m["wasted_wh"] += wasted
            if off:
                m["offline_h"] += 1
            else:
                m["readings"] += n_read
                m["transmissions"] += n_tx
            battery.append(b)
        planned += plan
        intervals.append(iv)
    m["alerts_dropped"] += pending is not None  # still held when the data ends
    m.update(start_wh=cap, final_wh=b)
    return dict(battery=np.array(battery), planned=np.array(planned), intervals=np.array(intervals), metrics=m)


def fixed_interval(train_sun, panel_w=PANEL_W, cap=BATTERY_WH, load_x=1.0) -> int:
    """No-forecast baseline: fastest interval with zero hours offline in the training years."""
    for iv in INTERVALS:
        if simulate(train_sun, panel_w=panel_w, cap=cap, fixed=iv, load_x=load_x)["metrics"]["offline_h"] == 0:
            return iv
    return INTERVALS[-1]


def self_check(runs: dict, cap: float) -> None:
    for name, r in runs.items():
        m = r["metrics"]
        balance = m["start_wh"] + m["harvest_wh"] - m["consumed_wh"] - m["wasted_wh"] - m["final_wh"]
        assert abs(balance) < 1e-9, f"{name}: energy balance off by {balance}"
        assert (r["battery"] >= 0).all() and (r["battery"] <= cap + 1e-12).all(), f"{name}: battery out of range"
    o = runs["oracle"]
    # Oracle forecast = truth and plan uses the same model, so plan and reality must coincide hour by hour.
    assert np.allclose(o["planned"], o["battery"], atol=1e-12), "oracle plan differs from reality"
    print("self-check passed: energy balance, battery in range, oracle plan == reality")


def run_all(var: str, truth: pd.DataFrame, fc: pd.DataFrame, panel_w=PANEL_W, cap=BATTERY_WH, load_x=1.0):
    train = truth.loc[truth.index.year < 2025, var]
    sun = fc[f"truth_{var}"]
    iv = fixed_interval(train, panel_w, cap, load_x)
    runs = {f"fixed ({iv} min)": simulate(sun, panel_w=panel_w, cap=cap, fixed=iv, load_x=load_x)}
    for name, col in [("persistence", "persistence"), ("xgboost", "xgb"), ("nwp", "nwp"), ("oracle", "truth")]:
        runs[name] = simulate(sun, fc[f"{col}_{var}"], panel_w, cap, load_x=load_x)
    return runs


def table(runs: dict) -> pd.DataFrame:
    rows = {}
    for name, r in runs.items():
        m = r["metrics"]
        days = pd.Series(r["intervals"]).value_counts()
        rows[name] = {"offline_h": m["offline_h"], "readings": m["readings"], "transmissions": m["transmissions"],
                      "wasted_wh": round(m["wasted_wh"], 2),
                      **{f"days_{iv}min": int(days.get(iv, 0)) for iv in INTERVALS}}
    return pd.DataFrame(rows).T


def main() -> None:
    truth = pd.read_csv(TRUTH, index_col="time_utc", parse_dates=True)
    fc = pd.read_csv(FORECASTS, index_col="time_utc", parse_dates=True)
    out = []
    for var in ["poa", "ghi"]:  # ghi = horizontal panel: sensitivity check on the ranking
        runs = run_all(var, truth, fc)
        self_check(runs, BATTERY_WH)
        t = table(runs)
        print(f"\n2025, sun = {var.upper()}, panel {PANEL_W} W, battery {BATTERY_WH} Wh")
        print(t.to_string())
        out.append(t.assign(sun=var))
    pd.concat(out).rename_axis("policy").to_csv(OUT)
    print("\nsaved:", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
