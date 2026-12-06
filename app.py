"""Streamlit demo: how much a sun forecast is worth to a solar sensor node. Offline.

Run: streamlit run app.py. Reads only the CSVs in data/; re-simulates 2025 on every slider move (~0.6 s).
"""
import altair as alt
import pandas as pd
import streamlit as st

import simulate as sim

WEEK_NAMES = ["Sunny", "Weather change", "Worst winter"]
CHART = {"fixed": "Fixed", "persistence": "Persistence", "nwp": "NWP forecast"}
NAMES = {"persistence": "Persistence", "xgboost": "XGBoost", "nwp": "NWP forecast", "oracle": "Oracle (true sun)"}


def fmt(n) -> str:
    return f"{int(n):,}"  # thousands separator ","


@st.cache_data
def load():
    truth = pd.read_csv(sim.TRUTH, index_col="time_utc", parse_dates=True)
    fc = pd.read_csv(sim.FORECASTS, index_col="time_utc", parse_dates=True)
    mae = pd.read_csv(sim.ROOT / "data" / "mae_2025.csv", index_col=0)
    return truth, fc, mae


def weeks(fc: pd.DataFrame) -> dict:
    """Start day of each week in the picker."""
    daily = fc["truth_poa"].groupby(fc.index.normalize()).sum()
    week = daily.rolling(7).sum().shift(-6).dropna()  # sun of the 7 days starting on each day
    winter = week[week.index.month.isin([12, 1, 2])]
    return {
        "Sunny": week.idxmax(),
        # Picked by hand to show a forecast failure (persistence empty on 9-10 Feb); the yearly tiles say how often.
        "Weather change": pd.Timestamp("2025-02-07"),
        "Worst winter": winter.idxmin(),
    }


st.set_page_config(page_title="What is a sun forecast worth?", layout="wide")
truth, fc, mae = load()
st.title("What is a sun forecast worth to a solar node?")
st.subheader("With a good forecast the node collects almost 3× more data than a safe fixed interval, "
             "without ever switching off.")
st.caption("Illustrative node near Syracuse (ESP32 + satellite transmitter), public data, year 2025. "
           "Not ArchMesh. Every midnight the node picks the sampling interval (5, 15 or 60 min) "
           "from the next day's forecast.")

with st.sidebar:
    st.header("Node")
    panel = st.slider("Panel (W)", 0.03, 0.10, sim.PANEL_W, 0.01)
    cap = st.slider("Battery (Wh)", 0.1, 0.5, sim.BATTERY_WH, 0.05)
    load_x = st.slider("Load (× datasheet values)", 0.5, 2.0, 1.0, 0.1)
    st.header("Week in the chart")
    week_name = st.radio("Week", WEEK_NAMES, label_visibility="collapsed")

runs = sim.run_all("poa", truth, fc, panel, cap, load_x)
sim.self_check(runs, cap)  # energy balance, battery range, oracle plan == reality: fail loudly, not silently
fixed_key = next(k for k in runs if k.startswith("fixed"))
fixed_iv = fixed_key.split("(")[1].split()[0]
m = {k: r["metrics"] for k, r in runs.items()}

c1, c2, c3 = st.columns(3)
c1.metric("Readings per year: NWP forecast vs fixed", f"{m['nwp']['readings'] / m[fixed_key]['readings']:.2f}×",
          f"{fmt(m['nwp']['readings'])} vs {fmt(m[fixed_key]['readings'])} (fixed at {fixed_iv} min)",
          delta_color="off")
c2.metric("Offline hours per year: NWP forecast", fmt(m["nwp"]["offline_h"]))
c3.metric("Offline hours per year: persistence (tomorrow = today)", fmt(m["persistence"]["offline_h"]))

# Battery chart for the chosen week
start = weeks(fc)[week_name]
hours = (fc.index >= start) & (fc.index < start + pd.Timedelta("7D"))
rows = []
for key, label in CHART.items():
    run = runs[fixed_key if key == "fixed" else key]
    label = f"{label} ({fixed_iv} min)" if key == "fixed" else label
    rows.append(pd.DataFrame({"hour": fc.index[hours], "battery": run["battery"][hours] / cap * 100, "policy": label}))
df = pd.concat(rows)
colors = alt.Scale(domain=list(df["policy"].unique()), range=["#7f7f7f", "#e8a33d", "#2f6fb0"])
lines = alt.Chart(df).mark_line().encode(
    x=alt.X("hour:T", title="Hour (UTC)", axis=alt.Axis(format="%d/%m", tickCount="day")),
    y=alt.Y("battery:Q", title="Battery (%)", scale=alt.Scale(domain=[0, 100])),
    color=alt.Color("policy:N", scale=colors, title=None, legend=alt.Legend(orient="bottom")))
# shortcut: "empty" = battery at 0 after the hour; every offline hour ends at 0 (an exact-zero online hour would also show)
empty = alt.Chart(df[df["battery"] <= 0]).mark_point(color="#c0392b", filled=True, size=50).encode(
    x="hour:T", y="battery:Q", tooltip=["policy", "hour:T"])
reserve = alt.Chart(pd.DataFrame({"y": [sim.RESERVE_WH / cap * 100]})).mark_rule(strokeDash=[6, 4], color="#999999").encode(y="y:Q")
st.markdown(f"**{week_name} week: {start:%d/%m} – {start + pd.Timedelta('6D'):%d/%m/%Y}**  "
            "· dashed line = overnight reserve · red dots = battery empty (node off)")
st.altair_chart(lines + reserve + empty, width="stretch")

with st.expander("Forecast error (MAE, 2025)"):
    t = mae.rename(index={"persistence": "Persistence", "xgb": "XGBoost", "nwp": "NWP forecast"},
                   columns={"hourly_poa": "Hourly, panel plane (W/m²)", "daily_poa": "Daily, panel plane (Wh/m²)",
                            "hourly_ghi": "Hourly, horizontal (W/m²)", "daily_ghi": "Daily, horizontal (Wh/m²)",
                            "skill_daily_poa": "Skill vs persistence (daily, panel plane)"})
    st.dataframe(t.round(2))
    st.caption("Hourly error over daylight hours only. Skill = 1 − error / persistence error.")

with st.expander("All policies, year 2025"):
    t = sim.table(runs).rename(index={fixed_key: f"Fixed ({fixed_iv} min)", **NAMES}, columns={
        "offline_h": "Offline hours", "readings": "Readings", "transmissions": "Transmissions",
        "wasted_wh": "Wasted energy (Wh)", "days_5min": "Days at 5 min", "days_15min": "Days at 15 min",
        "days_60min": "Days at 60 min"})
    st.dataframe(t)
    st.caption("Fixed: the fastest interval with no offline hours over 2015-2024, no forecast. "
               "Oracle: uses the true sun, the upper bound for this one-day-ahead policy. "
               "The NWP forecast assumes the node can receive it (e.g. through a gateway): "
               "the satellite transmitter is transmit-only.")

st.caption("Weather data: [Open-Meteo.com](https://open-meteo.com/) (ERA5, ICON-EU), licence "
           "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).")
