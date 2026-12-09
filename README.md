# solar-node-lab

How much is a sun forecast worth to a solar-powered sensor node? An illustrative node near Siracusa picks its sampling interval each day from five different forecasts; the demo compares hours offline and readings delivered. Offline Streamlit app, public data only.

Run: `pip install -r requirements.txt`, then `streamlit run app.py`. The fetch scripts need network once; the app and the simulator read only `data/`, which is committed.

## Data

`fetch_data.py` downloads hourly irradiance for Siracusa (37.08 N, 15.29 E), 2015-2025, from the Open-Meteo archive (ERA5 reanalysis, model pinned) into `data/irradiance_hourly.csv`. It runs once and needs network; nothing else does.

- Columns: `time_utc`, `ghi` (horizontal), `poa` (panel plane: tilt 52°, facing south), W/m².
- All times UTC. Each value is the mean of the hour ending at `time_utc`.
- Train years 2015-2024, test year 2025.
- Gaps up to 2 h are interpolated; longer gaps stop the script. ERA5 had none.
- Why Open-Meteo and not PVGIS: same provider as the archived weather forecast, and it covers 2025. PVGIS (satellite, likely more accurate) ends in 2023.
- POA is computed by Open-Meteo from its own model, not measured. Monthly POA/GHI ratio: 1.78 in December, 0.75 in June, so the panel choice matters most in winter.

`fetch_nwp.py` downloads the archived day-ahead weather forecast for 2025 into `data/nwp_hourly.csv` (same columns, same tilt and time convention).

- Source: Open-Meteo Previous Runs API, model ICON-EU (DWD, ~7 km, hourly, run every 3 h), pinned. It covers all of 2025 at this site.
- Values are `_previous_day1`: predicted 24 h before the hour they are for. The node decides at midnight UTC, so it only sees forecasts made the day before. No hindsight.
- Self-check: 8760 rows, same timestamps as the truth file, and the correlation with ERA5 peaks at zero shift (0.973, vs 0.92 one hour either side), so the hours line up.

## Forecasts

`forecast.py` builds, for every hour of 2025, what each method predicted at midnight before that day, and scores it against the ERA5 truth (`data/forecasts_2025.csv`, `data/mae_2025.csv`).

- Persistence: tomorrow = today, hour by hour. The baseline to beat.
- XGBoost: hour, day-of-year, clear-sky irradiance (pvlib), the same hour 24 h and 48 h earlier, yesterday's total. Trained on 2015-2024, default settings, one model for POA and one for GHI.
- NWP: the archived ICON-EU forecast above.
- Oracle: the truth itself, so not in the table. It is the ceiling in the simulator.
- Leakage test: changing one day's truth must not change any input for that day, only for the next two days.

| 2025 | Hourly MAE POA (W/m², daylight) | Daily MAE POA (Wh/m²) | Hourly MAE GHI | Daily MAE GHI | Skill vs persistence (daily POA) |
|---|---|---|---|---|---|
| Persistence | 80.6 | 859 | 56.2 | 591 | 0 |
| XGBoost | 70.9 | 754 | 50.9 | 533 | 0.12 |
| NWP | 56.8 | 523 | 40.8 | 377 | 0.39 |

Mean daily POA in 2025 is about 5,030 Wh/m², so the daily error is about 17% for persistence, 15% for XGBoost and 10% for NWP. A model that only sees past sun beats persistence a little; a weather forecast beats it clearly.

## Simulator

`simulate.py` runs an illustrative node hour by hour through 2025: sun → panel → battery → load. Not ArchMesh. Results in `data/sim_2025.csv`.

- Node: ESP32 (3.3 V, 30 mA awake for 3 s per reading, deep sleep ~10 µA; Espressif ESP32 Series Datasheet v5.3) and a Globalstar STX3 satellite transmitter (390 mA transmit, 9-byte messages, each sent 3 times; STX3 sales sheet 8545-0213-01 R-5 and preliminary user manual). 2 bytes per reading, sent in an hourly batch. Burst length (1 s) and awake time are assumed: the datasheets do not give them.
- Sized by margin, not by parts: a 0.05 W panel and a 0.1 Wh battery. On a median day the panel makes about twice what 5-minute sampling needs, the battery holds about one day, and the worst winter week falls short. Bigger parts never run out, and then no forecast matters. Losses 0.8. Battery starts full.
- Each midnight the policy picks 5, 15 or 60 minutes for the day: the most readings whose forecast day, simulated hour by hour, never empties the battery and ends above a 0.01 Wh reserve (the night until dawn at the 60-minute rate).
- Fixed baseline: the fastest interval with zero hours offline in 2015-2024 (15 minutes). No forecast.
- The oracle uses the real sun. It is the best this one-day-ahead policy can do, not the best possible schedule: in a dark spell a pessimistic forecast can save energy the oracle spent.
- The NWP line assumes the node can receive a forecast (for example via a gateway). The STX3 only transmits. The gap between XGBoost (runs on the node) and NWP is what such a downlink would be worth.

| 2025, 52° panel | Hours offline | Readings | Days at 5 / 15 / 60 min |
|---|---|---|---|
| Fixed (15 min) | 0 | 35,040 | 0 / 365 / 0 |
| Persistence | 32 | 102,255 | 352 / 10 / 3 |
| XGBoost | 32 | 102,639 | 354 / 8 / 3 |
| NWP | 0 | 102,240 | 350 / 15 / 0 |
| Oracle | 0 | 103,008 | 354 / 11 / 0 |

A forecast nearly triples the readings of the safe fixed setting. Only NWP and the oracle do it without going offline: persistence and XGBoost each miss the same three dark spells (9-10 Feb, 7-8 Mar, 16-17 Dec). With a horizontal panel (GHI) the ranking holds: oracle 0, NWP 6, persistence 41, XGBoost 59 hours offline.

## App

`streamlit run app.py` (English labels, works offline: reads only `data/`, usage stats off in `.streamlit/config.toml`).

- Headline: *With a good forecast the node collects almost 3× more data than a safe fixed interval, without ever switching off.*
- Three tiles for the whole year: NWP-forecast readings vs the fixed baseline, hours offline with the NWP forecast, hours offline with persistence.
- Battery chart (%) for one week: fixed, persistence and NWP forecast, with the night reserve and the empty hours marked. Weeks: the sunniest 7 days of 2025, the darkest 7 days starting in Dec-Feb, and 7-13 Feb, picked by hand because persistence runs out on 9-10 Feb.
- Sliders: panel 0.03-0.1 W, battery 0.1-0.5 Wh, consumption 0.5-2× the datasheet values. Each move re-simulates 2025 (about 0.6 s) and re-picks the fixed baseline from 2015-2024. At 0.1 W and 0.5 Wh the fixed setting already runs at 5 minutes and the forecast is worth nothing (1.00×).
- Expanders: forecast MAE table, and all five policies for the year.

## Gust alerts (extension)

`fetch_wind.py` downloads hourly ERA5 gusts at 10 m (km/h) into `data/wind_hourly.csv`; `alerts.py` runs the check. Not part of the app.

- A frost alert was tried first and dropped: ERA5 at Siracusa never goes below 2 °C in 2015-2025 (`fetch_temp.py`, `frost_check.py`, `data/temp_hourly.csv` are left from that attempt).
- The node sends an early alert when a gust is above 60 km/h (assumed limit for a small panel on a mast, no datasheet source yet), once per episode. An episode ends after 3 hours at or below 60. The hourly batch continues. Gusts threaten the hardware, not the battery; the only link to the energy model is the transmission, 0.00107 Wh (one 9-byte message, 3 bursts).
- An alert is sent only if, after the hour's load and the alert, the battery is still at or above the 0.01 Wh reserve. Otherwise it waits and is sent late while the gust stays above 60, or is dropped. The daily policy does not plan for alerts: a monthly allowance was tried and removed, because one alert (0.00107 Wh) costs about three days of the smoothed allowance and it changed almost nothing.
- 121 episodes in 2015-2025 (12 a year on average; 2025 had only 2). With truth as the sun, the 15-minute fixed setting sends all 121. The one-day oracle sends 116 (1 late, 5 dropped) and loses 193 readings out of 1.14 million. It is offline 26 hours against 25 without alerts; those 25 are one dark spell (10-11 Feb 2023), and the extra hour is on 9 Feb 2023, just before it. Checking the reserve before the alert, not after, gave 29 offline hours.
- Alerts fail where storms are dark: a gust episode during a dark spell is held until the battery recovers, and dropped if the gust ends first.
- Alerts are the events, so there is no detection score. ERA5 is smooth and probably understates local gusts.

## MOS (extension)

`fetch_nwp_train.py` downloads the 2024 archived forecast (Feb-Dec) into `data/nwp_2024_hourly.csv`; `mos.py` trains XGBoost on the NWP error and writes `data/mos_2025.csv`. Not part of the app.

- The 24 h-lead archive starts in late Jan 2024 (checked live: Jan 1-28 had 228 of 672 hours), so training is Feb-Dec 2024 and the test year is 2025. Nothing exists for ICON-EU before 2024 at that lead; the Historical Forecast API goes back to 2022 but holds short-lead forecasts, which have smaller errors than a real day-ahead one.
- Target: truth minus NWP. Inputs: NWP, clear-sky, hour (no day-of-year: one year would let it memorise dates). Forecast = NWP plus the predicted error, floored at 0, zero at night. Defaults, no tuning.
- Result: daily POA MAE 497 Wh/m² against 523 for raw NWP (bar set beforehand: under 500). GHI 370 against 377. The gain is not reliable: MOS is better on 193 of 365 days, and a 95% interval on the daily gain (7-day block bootstrap) is -24 to +74 Wh/m², so it includes zero. Five days make up 64% of the gain.
- In the simulator it is worse. POA, 0.05 W: raw NWP 0 hours offline, MOS 32 (102,240 against 102,639 readings); at 0.04 W 5 against 40; at 0.03 W 14 against 52. The offline hours are the three dark spells (9-10 Feb, 7-8 Mar, 16-17 Dec). On those days MOS forecasts far more sun than arrives, for example 7 Mar: truth 457, NWP 738, MOS 1,823 Wh/m². A mean error hides a few large misses, and those cost offline hours.
- Why: on average NWP under-forecasts overcast hours by about 100 W/m², and the model learned that lift. Dark spells are the exception, where NWP was already close, and the model has few examples (5 days under 25% of clear sky in 2024).
- Fixes tried on a holdout (train Feb-Aug 2024, test Sep-Dec 2024; 4 dark days, so noisy): one feature only (NWP over clear-sky) made dark days worse (+1,050 against +25 for NWP); adding the day's NWP total over clear-sky removed the dark-day over-forecast but daily MAE rose to 586 against 563. Not tried: shallower trees, a cap on the correction.
- Reading: with 11 months at 24 h lead, MOS does not beat raw NWP in a way that holds up. It needs more archive history.

## Data sources and licences

Data in `data/` is downloaded once by the fetch scripts and committed, so the app runs without network.

- Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
