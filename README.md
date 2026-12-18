# HAPT-plus
Python port and update of the Dept. of Commerce Housing for All Planning Tool (HAPT)

The HAPT+ is a dashboard of projected housing needs for Washington counties. It starts by recreating the "County Projections" tab of the HAPT spreadsheet. Quarto renders it to a static HTML page, so it needs no server.

## Layout

| Path | Contents |
|---|---|
| `HAPT_plus.ipynb` | The dashboard |
| `_quarto.yml`, `assets/` | Quarto settings, styling, logo, and the script that fills in the tables for the user's selections |
| `prep/` | Notebooks that download, clean and prepare the data, numbered in the order they run |
| `src/hapt_plus/` | Functions the prep notebooks use |
| `data/raw/` | Source files, in `raw_data.zip` |
| `data/intermediate/` | Downloads and cleaned inputs (not in the repository) |
| `data/dashboard/` | The small tables the dashboard reads |

## Build the dashboard

Install [Quarto](https://quarto.org) and [uv](https://docs.astral.sh/uv/), then run:

```
uv run quarto render
```

Open `HAPT_plus_dashboard/index.html`, or use `uv run quarto preview` to see changes as you work. This only needs the tables in `data/dashboard`, so there is no need to run the prep notebooks first.

## Update the data

Run the notebooks in `prep/` in order, then build the dashboard again:

1. `1_get_census_inputs.ipynb`: downloads Census data (needs a [Census API key](https://api.census.gov/data/key_signup.html) in the `CENSUS_KEY` environment variable). To set it on Windows, run this in a terminal, then restart the terminal or VS Code so it picks up the key:

   ```
   setx CENSUS_KEY "your-key"
   ```

2. `2_clean_inputs.ipynb`: unzips `data/raw/raw_data.zip` and cleans the OFM, CHAS, HUD and PUMS inputs
3. `3_make_dashboard_tables.ipynb`: does the calculations that don't depend on the user's selections and saves the dashboard's tables

These inputs are not calculated here. They are from Commerce's HAPT and are kept as CSVs in `data/raw/raw_data.zip`; to update them, edit or replace the unzipped files in `data/raw`, and update the zip too, since only the zip is in the repository:

| File | Contents |
|---|---|
| `hapt_psh_eh_net_need.csv` | Net new permanent supportive housing (PSH) units and emergency housing (EH) beds, by year and OFM series |
| `hapt_psh_eh_existing_2020.csv` | 2020 PSH and EH beds |
| `hapt_homelessness_need.csv` | Housing units needed for households experiencing homelessness |
| `vision_2050_population.csv` | PSRC VISION 2050 population, 2044 and 2050 |

The calculations that depend on the population target run in the browser, in `assets/HAPT_plus.js`.

## Host it

On Posit Connect Cloud, either publish the rendered `HAPT_plus_dashboard` folder as static HTML, or publish from GitHub with `HAPT_plus.ipynb` as the primary file. `requirements.txt` lists the packages that needs.
