# solar-node-lab

How much is a sun forecast worth to a solar-powered sensor node? An illustrative node near Siracusa picks its sampling interval each day from five different forecasts; the demo compares hours offline and readings delivered. Offline Streamlit app, public data only.

Work in progress.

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

## Data sources and licences

Data in `data/` is downloaded once by the fetch scripts and committed, so the app runs without network.

- Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
