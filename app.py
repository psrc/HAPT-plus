"""HAPT+ dashboard. Run with: uv run streamlit run app.py

This file has the selections and the Results tab; the Step-by-Step Calculations tab is in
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
    BASE_YEAR, FORMATION_RATE_YEARS, PROJECTION_YEARS, VACANCY_RATE, county_projection, for_county, load_inputs,
)
from steps_tab import steps_tab  # noqa: E402

SERIES_LABELS = {'low': 'Low', 'medium': 'Medium', 'high': 'High', 'vision_2050': 'VISION 2050'}
CUSTOM = 'custom'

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

def population_by_series(inputs, county_id, year):
    """Projected population by series. VISION 2050 is only there for PSRC counties in 2044 and 2050."""
    df = for_county(inputs.population_projections, county_id)
    return df[df['year'] == year].set_index('scenario')['population'].reindex(SERIES_LABELS).dropna()


def select_population(population, county, year):
    """Population projection menu. Returns the population target and a label for it."""
    options = [*population.index, CUSTOM]
    # Keep the choice when the county or year changes, unless it isn't available there
    if st.session_state.get('series') not in options:
        st.session_state['series'] = 'medium'
    st.session_state['series'] = st.session_state['series']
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


def sidebar(inputs):
    """All the selections. Returns them as a dictionary."""
    counties = inputs.population_projections.drop_duplicates('county').set_index('county')['county_id']
    with st.sidebar:
        st.image(ROOT / 'assets' / 'PSRClogo2016path.png')
        county = st.selectbox('County', counties.index, key='county')
        year = st.selectbox('Projection Year', PROJECTION_YEARS, key='year')
        population = population_by_series(inputs, counties[county], year)
        target, target_label = select_population(population, county, year)
        rates = st.segmented_control(
            'Household Formation Rates', FORMATION_RATE_YEARS, default=FORMATION_RATE_YEARS[0], required=True, key='rates',
            help='The share of people at each age who head their own household. The 2020 rates used in the original HAPT assume people keep '
                 'forming households as they did in 2020. The 2000 rates show the housing needed if household '
                 'formation returned to its 2000 level by the projection year as housing production increases.',
        )
        vacancy_rate = st.number_input(
            'Target Vacancy Rate (%)', min_value=0.0, max_value=15.0, value=VACANCY_RATE * 100, step=0.5, format='%.1f',
            key='vacancy_rate', help=f"The share of housing that is vacant when there is enough of it. Commerce's HAPT uses {VACANCY_RATE:.0%}.",
        ) / 100
        if not math.isclose(vacancy_rate, VACANCY_RATE):
            st.caption(f"Commerce's HAPT uses {VACANCY_RATE:.0%}, so these results won't match it.")
    return {
        'county': county, 'county_id': counties[county], 'year': year, 'population': population,
        'target': target, 'target_label': target_label, 'rates': rates, 'vacancy_rate': vacancy_rate,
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
    st.subheader(f'Table 1: OFM GMA Population Projections, {year}')
    html_table(
        f'<tr><td></td><th colspan="{len(population)}" scope="colgroup">{county} County Projected Population, {year}</th></tr>'
        f'<tr><td></td>{"".join(f"""<th scope="col">{SERIES_LABELS[s]}</th>""" for s in population.index)}</tr>',
        [(f'Projected Population ({year})', population)],
    )


def housing_need_table(choices, result):
    county, year = choices['county'], choices['year']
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
        f'{county} County, {year}. Population: {fmt(choices["target"])} ({choices["target_label"]}). '
        f'{choices["rates"]} household formation rates. {choices["vacancy_rate"] * 100:.1f}% target vacancy rate.'
    )
    levels = ''.join(f'<th rowspan="2" scope="col">{s}</th>' for s in ['30-50%', '50-80%', '80-100%', '100-120%', '120%+'])
    html_table(
        '<tr><td rowspan="3"></td><th rowspan="3" scope="col">Total</th>'
        '<th colspan="7" scope="colgroup">Affordability Level (% of Area Median Income)</th>'
        '<th rowspan="3" scope="col">Emergency Housing/<wbr>Shelter Beds</th></tr>'
        f'<tr><th colspan="2" scope="colgroup">0-30%</th>{levels}</tr>'
        f'<tr><th scope="col">Non-PSH</th><th scope="col">PSH{"***" if psh_note else ""}</th></tr>',
        [
            (f'Total Future Housing Needed ({year})**', result.summary.loc['total_future_need']),
            (f'Estimated Housing Supply ({BASE_YEAR})*', result.summary.loc['supply_2020']),
            (f'Net New Housing Needed ({BASE_YEAR}-{year})', result.summary.loc['net_new_need']),
        ],
    )
    notes = [
        f'\\* {BASE_YEAR} supply excludes homes in recreational use. Supply of permanent supportive housing (PSH) in '
        f'{BASE_YEAR} is beds. However, projections of Net New Housing Needed ({BASE_YEAR}-{year}) are in housing units.',
        f'\\*\\* Total Future Housing Needed ({year}) excludes {BASE_YEAR} homes in recreational use.',
    ]
    if psh_note:
        notes.append(f'\\*\\*\\* {psh_note}')
    st.caption('\n\n'.join(notes))


def results_tab(choices, result):
    population_table(choices)
    housing_need_table(choices, result)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

inputs = get_inputs()
choices = sidebar(inputs)
result = county_projection(
    inputs, choices['county_id'], choices['year'], choices['target'], choices['rates'], choices['vacancy_rate']
)

st.title('HAPT+')
st.markdown(
    'County-level housing projections, the first step in the future housing allocation process. '
    'Use the menus in the sidebar to choose a county, projection year and population projection.'
)
results, steps = st.tabs(['Results', 'Step-by-Step Calculations'])
with results:
    results_tab(choices, result)
with steps:
    steps_tab(inputs, choices, result)
