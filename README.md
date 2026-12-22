# HAPT-plus
Python port and update of the Dept. of Commerce Housing for All Planning Tool (HAPT)

The HAPT+ is a dashboard of projected housing needs for Washington counties. It starts by recreating the "County Projections" tab of the HAPT spreadsheet. It also shows each step of the calculations, from the source data to the results.

The projections can start from either of two base years: 2020, with the data the HAPT uses, or 2025, with the most recent data available.

## Layout

| Path | Contents |
|---|---|
| `app.py` | The Streamlit dashboard: selections, and the Results, Region and State Totals and Notes tabs |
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

1. `1_get_census_inputs.ipynb`: downloads Census data, including the household formation rates for 2020 (ACS 2016-2020), 2024 (ACS 2020-2024) and 2000 (2000 Census) (needs a [Census API key](https://api.census.gov/data/key_signup.html) in the `CENSUS_KEY` environment variable). To set it on Windows, run this in a terminal, then restart the terminal or VS Code so it picks up the key:

   ```
   setx CENSUS_KEY "your-key"
   ```

2. `2_clean_inputs.ipynb`: unzips `data/raw/raw_data.zip` and cleans the OFM, REMI, CHAS, HUD and PUMS inputs. The CHAS, PUMS and HUD years behind each base year are set in `VINTAGES`
3. `3_make_dashboard_tables.ipynb`: saves the tables the dashboard reads in `data/app`

These inputs are not calculated here. They are from Commerce's HAPT and are kept as CSVs in `data/raw/raw_data.zip`; to update them, edit or replace the unzipped files in `data/raw`, and update the zip too, since only the zip is in the repository:

| File | Contents |
|---|---|
| `hapt_psh_eh_net_need.csv` | Net new permanent supportive housing (PSH) units and emergency housing (EH) beds, by year and OFM series |
| `hapt_psh_eh_existing_2020.csv` | 2020 PSH and EH beds |
| `hapt_homelessness_need.csv` | Housing units needed for households experiencing homelessness |
| `vision_2050_population.csv` | PSRC VISION 2050 population, 2044 and 2050 |

### Base years

| Data | 2020 base year | 2025 base year |
|---|---|---|
| Population | OFM adjusted 2020 Census | OFM April 1, 2025 estimates (`ofm_saep_county.xlsx`) |
| Group quarters, housing units and occupied units | 2020 Census | OFM April 1, 2025 estimates (`ofm_saep_county.xlsx`) |
| Other noninstitutional group quarters | 2020 Census | 2020 Census share of the 2025 group quarters population |
| Seasonal and migrant worker units | ACS 2016-2020 | ACS 2020-2024 |
| Household formation and group quarters rates by age | ACS 2016-2020 | ACS 2020-2024 |
| CHAS tables | 2014-2018 | 2019-2023 |
| PUMS and HUD income limits | 2014-2018 and FY2018 | 2019-2023 and FY2023, to match the CHAS years |
| PUMA housing unit weights | 2010 PUMAs, 2020 Census | 2020 PUMAs, OFM 2025 estimates by tract (`ofm_saep_tract.xlsx`) |
| Homelessness, PSH and emergency housing | HAPT (2020) | HAPT (2020), until newer numbers are available |

The population projections are the same for both. In `data/app`, tables that differ between the base years have a `base_year` column.

The REMI forecast (`REMI_v3.4_base_adj_to_OFM.xlsx`, also in the zip) covers King, Kitsap, Pierce and Snohomish counties through 2060. It is an alternative to the OFM GMA projections for total population and for projected household size. The GMA projections and HAPT's PSH and emergency housing needs end in 2050, so 2051-2060 is only offered for these counties, with REMI, and shows the 2050 PSH and emergency housing needs.

All the calculations are in `src/hapt_plus/calculations.py`, and run each time a selection changes.

## Host it

On Posit Connect Cloud, publish from GitHub as a Streamlit app, with `app.py` as the primary file. `requirements.txt` lists the packages it needs.
