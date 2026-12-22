"""HAPT+ dashboard. Run with: uv run streamlit run app.py

This file has the selections and the Results, Region and State Totals and Notes tabs; the Step-by-Step Calculations tab is in
steps_tab.py. The calculations are in src/hapt_plus/calculations.py and start from the tables in
data/app.
"""

import math
import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / 'src'))  # so the app also runs where the hapt_plus package isn't installed

from hapt_plus.calculations import (  # noqa: E402
    BASE_YEARS, CURRENT_RATES_YEAR, FORMATION_RATES, LAST_GMA_YEAR, PROJECTION_YEARS, VACANCY_RATE, add_up_counties,
    county_projection, for_county, load_inputs,
)
from steps_tab import steps_tab  # noqa: E402

SERIES_LABELS = {'low': 'Low', 'medium': 'Medium', 'high': 'High', 'vision_2050': 'VISION 2050', 'remi': 'REMI'}
HOUSEHOLD_SIZE_SOURCES = {'gma': 'GMA', 'remi': 'REMI'}
CUSTOM = 'custom'
PSRC_COUNTIES = ['King', 'Kitsap', 'Pierce', 'Snohomish']

st.set_page_config(page_title='HAPT+', page_icon=':material/home_work:', layout='wide')
st.html(ROOT / 'assets' / 'app.css')


@st.cache_resource
def get_inputs():
    return load_inputs(ROOT / 'data' / 'app')


def fmt(x):
    return f'{x:,.0f}'


# ---------------------------------------------------------------------------
# Selections
# ---------------------------------------------------------------------------

def keep_choice(key, options, default):
    """Keep the choice when the county or year changes, unless it isn't available there."""
    if st.session_state.get(key) not in options:
        st.session_state[key] = default
    st.session_state[key] = st.session_state[key]


def select_year(projections):
    """Projection year menu. Only counties in the REMI forecast have years after 2050."""
    years = [y for y in PROJECTION_YEARS if y in set(projections['year'])]
    keep_choice('year', years, LAST_GMA_YEAR)
    return st.selectbox('Projection Year', years, key='year')


def select_base_year():
    return st.segmented_control(
        'Base Year', BASE_YEARS, default=BASE_YEARS[0], required=True, key='base_year',
        help='The year the housing need is counted from. 2020 uses the data in the original HAPT, mostly the 2020 Census. 2025 '
             'uses the most recent data available. See the Notes tab for the differences.',
    )


def rates_label(rates, base_year):
    """Household formation rates are shown by year: 2020 or 2024 for the base year's current rates, or 2000."""
    return str(CURRENT_RATES_YEAR[base_year]) if rates == 'current' else rates


def select_formation_rates(base_year):
    current = rates_label('current', base_year)
    keep_choice('rates', FORMATION_RATES, FORMATION_RATES[0])
    original = ' used in the original HAPT' if base_year == 2020 else ''
    return st.segmented_control(
        'Household Formation Rates', FORMATION_RATES, required=True, key='rates', format_func=lambda x: rates_label(x, base_year),
        help=f'The share of people at each age who head their own household. The {current} rates{original} assume people keep '
             f'forming households as they did in {current}. The 2000 rates show the housing needed if household '
             'formation returned to its 2000 level by the projection year as housing production increases.',
    )


def population_by_series(df, year):
    """Projected population by series. VISION 2050 is only there for PSRC counties in 2044 and 2050,
    and REMI for PSRC counties. After 2050 there is only REMI."""
    return df[df['year'] == year].set_index('scenario')['population'].reindex(SERIES_LABELS).dropna()


def select_population(population, county, year):
    """Population projection menu. Returns the population target and a label for it."""
    # A custom population has to be between Low and High, which end in 2050
    options = [*population.index, CUSTOM] if year <= LAST_GMA_YEAR else [*population.index]
    keep_choice('series', options, 'medium' if 'medium' in options else options[0])
    series = st.radio(
        'Population Projection', options, key='series',
        format_func=lambda s: 'Custom' if s == CUSTOM else f'{SERIES_LABELS[s]} ({fmt(population[s])})',
    )
    if series != CUSTOM:
        return population[series], SERIES_LABELS[series]

    low, high = math.ceil(population['low']), math.floor(population['high'])
    target = st.number_input(
        f'Custom population ({fmt(low)} to {fmt(high)})',
        min_value=low, max_value=high, value=round(population['medium']), step=1000,
        key=f'custom_population_{county}_{year}',  # start from the medium series in each county and year
        help='Must be between the OFM Low and High projections.',
    )
    return target, 'Custom'


def select_household_size_source(projections, year):
    """GMA or REMI switch for household size, for the counties in the REMI forecast."""
    if 'remi' not in set(projections['scenario']):
        return 'gma'
    options = ['gma', 'remi'] if year <= LAST_GMA_YEAR else ['remi']
    keep_choice('household_size_source', options, options[0])
    source = st.segmented_control(
        'Household Size Projection', options, required=True, key='household_size_source', format_func=HOUSEHOLD_SIZE_SOURCES.get,
        help='The population by age used to project household size. GMA is the OFM medium series, which the original HAPT '
             'uses. REMI is the regional forecast for King, Kitsap, Pierce and Snohomish counties.',
    )
    if year > LAST_GMA_YEAR:
        st.caption(f'The GMA projections end in {LAST_GMA_YEAR}, so only REMI is available for {year}.')
    return source


def sidebar(inputs):
    """All the selections. Returns them as a dictionary."""
    counties = inputs.population_projections.drop_duplicates('county').set_index('county')['county_id']
    with st.sidebar:
        st.image(ROOT / 'assets' / 'PSRClogo2016path.png')
        county = st.selectbox('County', counties.index, key='county')
        projections = for_county(inputs.population_projections, counties[county])
        base_year = select_base_year()
        year = select_year(projections)
        population = population_by_series(projections, year)
        target, target_label = select_population(population, county, year)
        household_size_source = select_household_size_source(projections, year)
        rates = select_formation_rates(base_year)
        vacancy_rate = st.number_input(
            'Target Vacancy Rate (%)', min_value=0.0, max_value=15.0, value=VACANCY_RATE * 100, step=0.5, format='%.1f',
            key='vacancy_rate', help=f"The share of housing that is vacant when there is enough of it. Commerce's HAPT uses {VACANCY_RATE:.0%}.",
        ) / 100
        if not math.isclose(vacancy_rate, VACANCY_RATE):
            st.caption(f"Commerce's HAPT uses {VACANCY_RATE:.0%}, so these results won't match it.")
    return {
        'series': st.session_state['series'], 'county': county, 'county_id': counties[county], 'year': year, 'population': population,
        'target': target, 'target_label': target_label, 'rates': rates, 'rates_label': rates_label(rates, base_year),
        'vacancy_rate': vacancy_rate, 'base_year': base_year,
        'household_size_source': household_size_source,
    }


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------

def html_table(head, rows):
    """HTML table with a header made of <tr> rows. rows: (label, values) pairs."""
    body = ''.join(
        f'<tr><th scope="row">{label}</th>{"".join(f"<td>{fmt(v)}</td>" for v in values)}</tr>' for label, values in rows
    )
    st.html(f'<div class="hapt-table"><table><thead>{head}</thead><tbody>{body}</tbody></table></div>')


def population_table(choices):
    county, year, population = choices['county'], choices['year'], choices['population']
    st.subheader(f'Table 1: Population Projections, {year}')
    html_table(
        f'<tr><td></td><th colspan="{len(population)}" scope="colgroup">{county} County Projected Population, {year}</th></tr>'
        f'<tr><td></td>{"".join(f"""<th scope="col">{SERIES_LABELS[s]}</th>""" for s in population.index)}</tr>',
        [(f'Projected Population ({year})', population)],
    )
    sources = []
    if 'medium' in population:
        sources.append("Low, Medium and High are OFM's Growth Management Act (GMA) projections.")
    if 'remi' in population:
        sources.append('REMI is the regional forecast for King, Kitsap, Pierce and Snohomish counties.')
    st.caption(' '.join(sources))


def need_table(summary, year, base_year, psh_note=None):
    """Table 2 and its notes, for a county or a group of counties. summary: countywide_summary() or a total of them."""
    # Marks the columns that use 2050 numbers for a later year
    held = '†' if year > LAST_GMA_YEAR else ''
    # Marks the columns that still use HAPT's 2020 numbers when the base year is later
    older = '‡' if base_year != 2020 else ''

    levels = ''.join(f'<th rowspan="2" scope="col">{s}</th>' for s in ['30-50%', '50-80%', '80-100%', '100-120%', '120%+'])
    html_table(
        '<tr><td rowspan="3"></td><th rowspan="3" scope="col">Total</th>'
        '<th colspan="7" scope="colgroup">Affordability Level (% of Area Median Income)</th>'
        '<th rowspan="3" scope="col">Emergency Housing/<wbr>Shelter Beds' + held + older + '</th></tr>'
        f'<tr><th colspan="2" scope="colgroup">0-30%</th>{levels}</tr>'
        f'<tr><th scope="col">Non-PSH</th><th scope="col">PSH{"***" if psh_note else ""}{held}{older}</th></tr>',
        [
            (f'Total Future Housing Needed ({year})**', summary.loc['total_future_need']),
            (f'Estimated Housing Supply ({base_year})*', summary.loc['base_supply']),
            (f'Net New Housing Needed ({base_year}-{year})', summary.loc['net_new_need']),
        ],
    )
    notes = [
        f'\\* {base_year} supply excludes homes in recreational use. Supply of permanent supportive housing (PSH) in '
        f'{base_year} is beds. However, projections of Net New Housing Needed ({base_year}-{year}) are in housing units.',
        f'\\*\\* Total Future Housing Needed ({year}) excludes {base_year} homes in recreational use.',
    ]
    if psh_note:
        notes.append(f'\\*\\*\\* {psh_note}')
    if held:
        notes.append(f'† Net new PSH and emergency housing needs are the {LAST_GMA_YEAR} estimates. See the Notes tab.')
    if older:
        notes.append(f"‡ PSH and emergency housing numbers are still Commerce's 2020 estimates, not {base_year}. See the Notes tab.")
    st.caption('\n\n'.join(notes))


def housing_need_table(choices, result):
    county, year, base_year = choices['county'], choices['year'], choices['base_year']
    psh = result.psh_net_need
    psh_uncapped = result.psh_eh.loc['target', 'psh_net_need']

    psh_note = None
    if psh_uncapped > psh:
        psh_note = (
            f"The County's total projected net PSH need is {fmt(psh_uncapped)} units, which exceeds the {year} projected "
            f'net housing need for the 0-30% income group. The HAPT+ caps the PSH net need at {fmt(psh)} to maintain '
            'consistency with total projected housing needs, but additional measures will be necessary at the local '
            'level to ensure the full PSH need is met.'
        )
    elif psh_uncapped == 0:
        psh_note = (
            'Insufficient data on existing populations eligible for permanent supportive housing is available to '
            'accurately project future PSH need in this county. Because members of these populations are almost '
            'certainly present in the community, some future need for PSH is anticipated, though zero net need is '
            'reported in the model.'
        )

    st.subheader('Table 2: Projected Countywide Housing Needs')
    st.markdown(
        f'{county} County, {base_year}-{year}. Population: {fmt(choices["target"])} ({choices["target_label"]}). '
        f'{HOUSEHOLD_SIZE_SOURCES[choices["household_size_source"]]} household size projection. '
        f'{choices["rates_label"]} household formation rates. {choices["vacancy_rate"] * 100:.1f}% target vacancy rate.'
    )
    need_table(result.summary, year, base_year, psh_note)


def results_tab(choices, result):
    population_table(choices)
    housing_need_table(choices, result)


# ---------------------------------------------------------------------------
# Region and state totals
# ---------------------------------------------------------------------------

@st.cache_data(show_spinner='Adding up the counties...', max_entries=200)
def totals(county_ids, year, series, rates, vacancy_rate, household_size_source, base_year):
    return add_up_counties(get_inputs(), county_ids, year, series, rates, vacancy_rate, household_size_source, base_year)


def area_table(title, area, counties, choices, household_size):
    """Table 2 added up for a group of counties. counties: county IDs by name."""
    year, base_year, series = choices['year'], choices['base_year'], choices['series']
    st.subheader(title)
    summary, by_county = totals(
        tuple(counties), year, series, choices['rates'], choices['vacancy_rate'], choices['household_size_source'], base_year,
    )
    st.markdown(
        f'{area}, {base_year}-{year}. Population: {fmt(by_county["population"].sum())} ({SERIES_LABELS[series]}). '
        f'{household_size} household size projection. {choices["rates_label"]} household formation rates. '
        f'{choices["vacancy_rate"] * 100:.1f}% target vacancy rate.'
    )
    names = {county_id: name for name, county_id in counties.items()}
    capped = [names[i] for i in by_county.index[by_county['psh_net_need_uncapped'] > by_county['psh_net_need']]]
    no_data = [names[i] for i in by_county.index[by_county['psh_net_need_uncapped'] == 0]]
    psh_notes = []
    if capped:
        psh_notes.append(
            f"The total projected net PSH need is {fmt(by_county['psh_net_need_uncapped'].sum())} units. The table shows less "
            f"because PSH is capped in counties where it exceeds the county's net housing need for the 0-30% income group: {', '.join(capped)}."
        )
    if no_data:
        psh_notes.append(f"There isn't enough data to project PSH need in some counties, so they are counted as zero: {', '.join(no_data)}.")
    need_table(summary, year, base_year, ' '.join(psh_notes))


def totals_tab(inputs, choices):
    year, series, source = choices['year'], choices['series'], choices['household_size_source']
    st.markdown(
        'These tables add up the county results in Table 2. Every county is calculated on its own, with the selections in '
        'the sidebar; nothing is calculated for the region or state as a whole. The county you select does not change the totals.'
    )
    if series == CUSTOM:
        st.info('A custom population is only for one county, so it has no totals. Choose another population projection in the sidebar.')
        return

    county_ids = inputs.population_projections.drop_duplicates('county').set_index('county')['county_id']
    area_table(
        'PSRC Region: Projected Housing Needs', 'King, Kitsap, Pierce and Snohomish counties', county_ids[PSRC_COUNTIES], choices,
        HOUSEHOLD_SIZE_SOURCES[source],
    )
    if series in ('low', 'medium', 'high'):
        area_table(
            'Washington State: Projected Housing Needs', 'All 39 counties', county_ids, choices,
            'GMA' if source == 'gma' else 'REMI (PSRC counties) and GMA (all other counties)',
        )
    else:
        st.subheader('Washington State: Projected Housing Needs')
        st.info(
            f'{SERIES_LABELS[series]} only covers the four PSRC counties, so there is no statewide total. For one, choose Low, '
            f'Medium or High{f" and a year through {LAST_GMA_YEAR}" if year > LAST_GMA_YEAR else ""} in the sidebar.'
        )


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------

BASE_YEAR_SOURCES = '''
| Data | 2020 base year | 2025 base year |
|---|---|---|
| Population | OFM, adjusted 2020 Census | OFM estimate, April 1, 2025 |
| Group quarters and housing units | 2020 Census | OFM estimates, April 1, 2025 |
| Other noninstitutional group quarters | 2020 Census | 2020 Census share of the 2025 group quarters population |
| Seasonal and migrant worker units | ACS 2016-2020 | ACS 2020-2024 |
| Household formation and group quarters rates by age | ACS 2016-2020 | ACS 2020-2024 |
| Households, cost burden and affordability by income | HUD CHAS 2014-2018 | HUD CHAS 2019-2023 |
| Income levels above 80% and 100% AMI | ACS PUMS 2014-2018, HUD 2018 income limits | ACS PUMS 2019-2023, HUD 2023 income limits |
| Homelessness, PSH and emergency housing | Commerce's HAPT (2020) | Commerce's HAPT (2020) |
'''


def notes_tab():
    st.subheader('Base year: 2020 or 2025')
    st.markdown(
        'The base year is the starting point: its housing supply is subtracted from the housing needed in the projection year. '
        'With 2025, homes built from 2020 to 2025 count as supply, so the net new housing needed covers fewer years and is not '
        'directly comparable to the 2020 numbers.\n\n'
        'The 2025 base year uses the most recent data available, so not all of it is from 2025:'
    )
    st.markdown(BASE_YEAR_SOURCES)
    st.markdown(
        "- **Estimates, not a count.** OFM's 2025 numbers are estimates. The number of occupied homes sets the starting "
        'household size, so it has a large effect on the results.\n'
        '- **Homelessness, PSH and emergency housing.** These are the same 2020 numbers for both base years, until newer '
        'ones are available. The net new PSH and emergency housing need is counted from 2020.\n'
        '- **Population projections.** These are the same for both base years.'
    )
    st.subheader(f'Permanent supportive housing and emergency housing after {LAST_GMA_YEAR}')
    st.markdown(
        f"The estimates of permanent supportive housing (PSH) and emergency housing need come from Commerce's HAPT. They "
        f"were made for OFM's GMA population projections, which end in {LAST_GMA_YEAR}, so there are no estimates for later years.\n\n"
        f'For {LAST_GMA_YEAR + 1}-{PROJECTION_YEARS[-1]}, the dashboard shows the net new PSH and emergency housing need for '
        f"{LAST_GMA_YEAR}, at REMI's {LAST_GMA_YEAR} population. These numbers stay the same in every year after {LAST_GMA_YEAR}, "
        'while the rest of the housing need keeps changing with the population. They are likely to be low if the population keeps growing.'
    )


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

inputs = get_inputs()
choices = sidebar(inputs)
result = county_projection(
    inputs, choices['county_id'], choices['year'], choices['target'], choices['rates'], choices['vacancy_rate'],
    choices['household_size_source'], choices['base_year'],
)

st.title('HAPT+')
st.markdown(
    'County-level housing projections, the first step in the future housing allocation process. '
    'Use the menus in the sidebar to choose a county, base year, projection year and population projection.'
)
results, region_state, steps, notes = st.tabs(
    ['Results', 'Region and State Totals', 'Step-by-Step Calculations', 'Notes'], key='tab', on_change='rerun',
)
with results:
    results_tab(choices, result)
with region_state:
    if region_state.open:  # it runs every county, so only when it is showing
        totals_tab(inputs, choices)
with steps:
    steps_tab(inputs, choices, result)
with notes:
    notes_tab()
