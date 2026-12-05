# solar-node-lab

How much is a sun forecast worth to a solar-powered sensor node? An illustrative node near Siracusa picks its sampling interval each day from five different forecasts; the demo compares hours offline and readings delivered. Offline Streamlit app, public data only.

Work in progress.

## Data sources and licences

Data in `data/` is downloaded once by the fetch scripts and committed, so the app runs without network.

- Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
- Solar radiation data from [PVGIS](https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en), © European Union, reused under the [European Commission reuse notice](https://data.jrc.ec.europa.eu/licence/com_reuse) (Decision 2011/833/EU).
