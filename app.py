"""Streamlit demo: how much a sun forecast is worth to a solar sensor node. Offline, Italian labels.

Run: streamlit run app.py. Reads only the CSVs in data/; re-simulates 2025 on every slider move (~0.6 s).
"""
import altair as alt
import pandas as pd
import streamlit as st

import simulate as sim

WEEK_NAMES = ["Soleggiata", "Cambio di tempo", "Peggiore invernale"]
CHART = {"fixed": "Fisso", "persistence": "Persistenza", "nwp": "Previsione meteo (NWP)"}
NAMES = {"persistence": "Persistenza", "xgboost": "XGBoost", "nwp": "Previsione meteo (NWP)", "oracle": "Oracolo (sole vero)"}


def fmt(n) -> str:
    return f"{int(n):,}".replace(",", ".")  # Italian thousands separator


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
        "Soleggiata": week.idxmax(),
        # Picked by hand to show a forecast failure (persistence empty on 9-10 Feb); the yearly tiles say how often.
        "Cambio di tempo": pd.Timestamp("2025-02-07"),
        "Peggiore invernale": winter.idxmin(),
    }


st.set_page_config(page_title="Quanto vale una previsione del sole?", layout="wide")
truth, fc, mae = load()
st.title("Quanto vale una previsione del sole per un nodo solare?")
st.subheader("Con una buona previsione il nodo raccoglie quasi 3× più dati di un intervallo fisso sicuro, "
             "senza mai spegnersi.")
st.caption("Nodo illustrativo vicino a Siracusa (ESP32 + trasmettitore satellitare), dati pubblici, anno 2025. "
           "Non è ArchMesh. Ogni mezzanotte il nodo sceglie l'intervallo di campionamento (5, 15 o 60 min) "
           "in base alla previsione del giorno dopo.")

with st.sidebar:
    st.header("Nodo")
    panel = st.slider("Pannello (W)", 0.03, 0.10, sim.PANEL_W, 0.01)
    cap = st.slider("Batteria (Wh)", 0.1, 0.5, sim.BATTERY_WH, 0.05)
    load_x = st.slider("Consumo (× valori da datasheet)", 0.5, 2.0, 1.0, 0.1)
    st.header("Settimana nel grafico")
    week_name = st.radio("Settimana", WEEK_NAMES, label_visibility="collapsed")

runs = sim.run_all("poa", truth, fc, panel, cap, load_x)
sim.self_check(runs, cap)  # energy balance, battery range, oracle plan == reality: fail loudly, not silently
fixed_key = next(k for k in runs if k.startswith("fixed"))
fixed_iv = fixed_key.split("(")[1].split()[0]
m = {k: r["metrics"] for k, r in runs.items()}

c1, c2, c3 = st.columns(3)
c1.metric("Letture in un anno: previsione meteo vs fisso", f"{m['nwp']['readings'] / m[fixed_key]['readings']:.2f}×",
          f"{fmt(m['nwp']['readings'])} contro {fmt(m[fixed_key]['readings'])} (fisso a {fixed_iv} min)",
          delta_color="off")
c2.metric("Ore spente in un anno: previsione meteo", fmt(m["nwp"]["offline_h"]))
c3.metric("Ore spente in un anno: persistenza (domani = oggi)", fmt(m["persistence"]["offline_h"]))

# Battery chart for the chosen week
start = weeks(fc)[week_name]
hours = (fc.index >= start) & (fc.index < start + pd.Timedelta("7D"))
rows = []
for key, label in CHART.items():
    run = runs[fixed_key if key == "fixed" else key]
    label = f"{label} ({fixed_iv} min)" if key == "fixed" else label
    rows.append(pd.DataFrame({"ora": fc.index[hours], "batteria": run["battery"][hours] / cap * 100, "politica": label}))
df = pd.concat(rows)
colors = alt.Scale(domain=list(df["politica"].unique()), range=["#7f7f7f", "#e8a33d", "#2f6fb0"])
lines = alt.Chart(df).mark_line().encode(
    x=alt.X("ora:T", title="Ora (UTC)", axis=alt.Axis(format="%d/%m", tickCount="day")),
    y=alt.Y("batteria:Q", title="Batteria (%)", scale=alt.Scale(domain=[0, 100])),
    color=alt.Color("politica:N", scale=colors, title=None, legend=alt.Legend(orient="bottom")))
# shortcut: "empty" = battery at 0 after the hour; every offline hour ends at 0 (an exact-zero online hour would also show)
empty = alt.Chart(df[df["batteria"] <= 0]).mark_point(color="#c0392b", filled=True, size=50).encode(
    x="ora:T", y="batteria:Q", tooltip=["politica", "ora:T"])
reserve = alt.Chart(pd.DataFrame({"y": [sim.RESERVE_WH / cap * 100]})).mark_rule(strokeDash=[6, 4], color="#999999").encode(y="y:Q")
st.markdown(f"**Settimana {week_name.lower()}: {start:%d/%m} – {start + pd.Timedelta('6D'):%d/%m/%Y}**  "
            "· linea tratteggiata = riserva per la notte · punti rossi = batteria vuota (nodo spento)")
st.altair_chart(lines + reserve + empty, width="stretch")

with st.expander("Errore delle previsioni (MAE, 2025)"):
    t = mae.rename(index={"persistence": "Persistenza", "xgb": "XGBoost", "nwp": "Previsione meteo (NWP)"},
                   columns={"hourly_poa": "Orario, pannello (W/m²)", "daily_poa": "Giornaliero, pannello (Wh/m²)",
                            "hourly_ghi": "Orario, orizzontale (W/m²)", "daily_ghi": "Giornaliero, orizzontale (Wh/m²)",
                            "skill_daily_poa": "Skill vs persistenza (giornaliero, pannello)"})
    st.dataframe(t.round(2))
    st.caption("Errore orario solo nelle ore di luce. Skill = 1 − errore / errore della persistenza.")

with st.expander("Tutte le politiche, anno 2025"):
    t = sim.table(runs).rename(index={fixed_key: f"Fisso ({fixed_iv} min)", **NAMES}, columns={
        "offline_h": "Ore spente", "readings": "Letture", "transmissions": "Trasmissioni",
        "wasted_wh": "Energia sprecata (Wh)", "days_5min": "Giorni a 5 min", "days_15min": "Giorni a 15 min",
        "days_60min": "Giorni a 60 min"})
    st.dataframe(t)
    st.caption("Fisso: l'intervallo più veloce senza ore spente negli anni 2015-2024, nessuna previsione. "
               "Oracolo: usa il sole vero, il massimo per questa politica a un giorno. "
               "La previsione meteo presuppone che il nodo possa riceverla (es. tramite gateway): "
               "il trasmettitore satellitare trasmette soltanto.")

st.caption("Dati meteo: [Open-Meteo.com](https://open-meteo.com/) (ERA5, ICON-EU), licenza "
           "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).")
