# HAPT-plus
Python port and update of the Dept. of Commerce Housing for All Planning Tool (HAPT)

The HAPT+ is a dashboard of projected housing needs for Washington counties. It starts by recreating the "County Projections" tab of the HAPT spreadsheet. It also shows each step of the calculations, from the source data to the results.

## Layout

| Path | Contents |
|---|---|
| `app.py` | The Streamlit dashboard: selections and the Results tab |
| `steps_tab.py` | The Step-by-Step Calculations tab: explanations, intermediate tables and code for each step |
| `.streamlit/config.toml`, `assets/app.css` | Colors, font and table styling for the dashboard |
| `prep/` | Notebooks that download, clean and prepare the data, numbered in the order they run |
| `src/hapt_plus/calculations.py` | The calculations, one function per step. Start here to review the method |
| `src/hapt_plus/` | Other functions: the vacancy chain, PUMS shares, and Census and HUD downloads |
| `data/raw/` | Source files, in `raw_data.zip` |
| `data/intermediate/` | Downloads and cleaned inputs (not in the repository) |
| `data/app/` | Cleaned source data the dashboard reads and the calculations start from |

## Run the dashboard

Install [uv](https://docs.astral.sh/uv/), then run:

```
uv run streamlit run app.py
```

It only needs the tables in `data/app`, so there is no need to run the prep notebooks first.

## Update the data

Run the notebooks in `prep/` in order, then restart the dashboard:

1. `1_get_census_inputs.ipynb`: downloads Census data, including the 2020 (ACS 2016-2020) and 2000 (2000 Census) household formation rates (needs a [Census API key](https://api.census.gov/data/key_signup.html) in the `CENSUS_KEY` environment variable). To set it on Windows, run this in a terminal, then restart the terminal or VS Code so it picks up the key:

   ```
   setx CENSUS_KEY "your-key"
   ```

2. `2_clean_inputs.ipynb`: unzips `data/raw/raw_data.zip` and cleans the OFM, CHAS, HUD and PUMS inputs
3. `3_make_dashboard_tables.ipynb`: saves the tables the dashboard reads in `data/app`

These inputs are not calculated here. They are from Commerce's HAPT and are kept as CSVs in `data/raw/raw_data.zip`; to update them, edit or replace the unzipped files in `data/raw`, and update the zip too, since only the zip is in the repository:

| File | Contents |
|---|---|
| `hapt_psh_eh_net_need.csv` | Net new permanent supportive housing (PSH) units and emergency housing (EH) beds, by year and OFM series |
| `hapt_psh_eh_existing_2020.csv` | 2020 PSH and EH beds |
| `hapt_homelessness_need.csv` | Housing units needed for households experiencing homelessness |
| `vision_2050_population.csv` | PSRC VISION 2050 population, 2044 and 2050 |

All the calculations are in `src/hapt_plus/calculations.py`, and run each time a selection changes.

## Host it

On Posit Connect Cloud, publish from GitHub as a Streamlit app, with `app.py` as the primary file. `requirements.txt` lists the packages it needs.
