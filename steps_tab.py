"""The Step-by-Step Calculations tab of the HAPT+ dashboard (app.py).

Shows the explanation, intermediate tables and code for each step. Nothing is calculated here: the
tables come from calculations.county_projection(), and the code shown is the code that ran.
"""

import inspect

import pandas as pd
import streamlit as st

from hapt_plus import calculations as calc
from hapt_plus import vacancy_chain
from hapt_plus.calculations import for_base_year, for_county

WHOLE, SIZE, SHARE = '{:,.0f}', '{:.3f}', '{:.1%}'
SERIES = {'low': 'OFM Low', 'medium': 'OFM Medium', 'high': 'OFM High', 'target': 'Your population'}
# Where the base year data comes from, by base year
SOURCES = {
    2020: {
        'population': 'OFM, adjusted 2020 Census', 'housing': '2020 Census', 'other_gq': '2020 Census', 'acs': 'ACS 2016-2020',
        'chas': 'HUD CHAS 2014-2018', 'pums': 'ACS PUMS 2014-2018',
    },
    2025: {
        'population': 'OFM estimate, April 1, 2025', 'housing': 'OFM estimate, April 1, 2025',
        'other_gq': '2025 group quarters x the 2020 Census share', 'acs': 'ACS 2020-2024',
        'chas': 'HUD CHAS 2019-2023', 'pums': 'ACS PUMS 2019-2023',
    },
}
AGE_SOURCES = {'gma': 'OFM GMA medium series', 'remi': 'REMI forecast'}


# ---------------------------------------------------------------------------
# Display helpers
# ---------------------------------------------------------------------------

def show_table(title, df, default=WHOLE, formats=None):
    """Table with a title. formats: number format by column name, where it isn't the default."""
    st.markdown(f'**{title}**')
    columns = {c: (formats or {}).get(c, default) for c in df.columns if pd.api.types.is_numeric_dtype(df[c])}
    st.dataframe(df.style.format(columns), height='content')


def show_calculation(title, rows):
    """A calculation as a list. rows: (item, value, number format, how it is calculated)."""
    st.markdown(f'**{title}**')
    body = ''.join(
        f'<tr><th scope="row">{item}</th><td>{fmt.format(value)}</td><td class="how">{how}</td></tr>'
        for item, value, fmt, how in rows
    )
    st.html(
        '<div class="hapt-table"><table><thead><tr><th scope="col">Item</th><th scope="col">Value</th>'
        f'<th scope="col">Source or calculation</th></tr></thead><tbody>{body}</tbody></table></div>'
    )


def show_code(key, *functions):
    if st.toggle('Show code', key=f'code_{key}'):
        st.code('\n\n'.join(inspect.getsource(f) for f in functions), language='python')


def by_year(df, column):
    """Ages down the side, years across the top."""
    ages = df['age'].drop_duplicates()
    table = df.pivot(index='age', columns='year', values=column).loc[ages]
    table.loc['Total'] = table.sum()
    return table.rename_axis('Age').rename(columns=str)


def with_total(df, columns=None):
    """Add a total row. columns: the ones to add up, where it isn't all of them."""
    total = df[columns or df.columns].sum()
    return pd.concat([df, total.to_frame('Total').T]).rename_axis(df.index.name)


def renamed(df, index_name, **columns):
    """Keep and rename columns, in the order given."""
    return df[list(columns)].rename(columns=columns).rename_axis(index_name)


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------

def step_1(inputs, choices, result):
    base, base_year, sources = result.base, result.base_year, SOURCES[result.base_year]
    st.markdown(
        'Not everyone lives in a household. People in group quarters, such as dormitories, nursing homes and prisons, '
        "don't need a housing unit, so they are taken out of the population first."
    )
    show_calculation(f'{base_year} starting point', [
        ('Population', base['population'], WHOLE, sources['population']),
        ('Group quarters population', base['gq_population'], WHOLE, sources['housing']),
        ('Population in households', base['household_population'], WHOLE, 'Population - group quarters population'),
        ('Other noninstitutional group quarters', base['gq_other_noninstitutional'], WHOLE, f"{sources['other_gq']}. Many are people in shelters"),
        ('Group quarters share for projections', base['gq_share'], '{:.2%}',
         '(Group quarters - other noninstitutional) / population. People in shelters stay in, so their housing need is counted'),
    ])
    population = shown_years(result.household_population, choices['year'])
    show_table(f"Projected population by age, {AGE_SOURCES[choices['household_size_source']]}", by_year(population, 'population'))
    rates = renamed(inputs.rates_by_age.set_index('age'), 'Age', gq_rate='Group quarters rate')
    show_table(f"Share of people in group quarters by age, Washington state ({sources['acs']})", rates, '{:.2%}')
    show_table('Population in households by age: population x (1 - group quarters rate)', by_year(population, 'household_population'))
    st.caption('The age tables are only used to work out how household size changes over time (step 2).')
    show_code(1, calc.starting_point, calc.household_population_by_age)


def shown_years(df, year):
    """Every fifth year and the projection year. REMI has every year, which is too many to show."""
    return df[(df['year'] % 5 == 0) | (df['year'] == year) | (df['source'] == 'gma')]


def step_2(inputs, choices, result):
    year, rates, source = choices['year'], choices['rates_label'], AGE_SOURCES[choices['household_size_source']]
    base_year, sources, current = result.base_year, SOURCES[result.base_year], calc.CURRENT_RATES_YEAR[result.base_year]
    modeled_base = result.modeled_household_size_current_rates.loc[base_year, 'household_size']
    size = result.household_size.loc[year]
    st.markdown(
        'The household formation rate is the share of people at each age who head their own household. Multiplying it '
        'by the population at each age gives the number of households, and so the average household size. Household '
        'size changes over time as the population ages.'
    )
    if choices['household_size_source'] == 'remi':
        st.markdown('You selected REMI, so this step uses the population by age in the REMI forecast instead of the OFM GMA projections.')
    formation = renamed(
        inputs.rates_by_age.set_index('age'), 'Age',
        formation_rate_current=f"{current} rates ({sources['acs']})", formation_rate_2000='2000 rates (2000 Census)',
    )
    show_table(f'Household formation rates by age, Washington state. You selected {rates}', formation, SHARE)
    show_table(f'Households by age, with {rates} rates: population in households x household formation rate', by_year(shown_years(result.households, year), 'households'))
    show_table(
        f'Modeled household size, with {rates} rates ({source})',
        renamed(result.modeled_household_size, 'Year', household_population='Population in households',
                households='Households', household_size='Household size'),
        formats={'Household size': SIZE},
    )
    st.markdown(
        f'The modeled sizes use statewide rates, so they are only used for the *change* since {base_year}. That change is '
        f"applied to {choices['county']} County's actual {base_year} household size, which is the same with GMA or REMI."
        + (f' The change is measured from {base_year} household size with {current} rates, so it includes a return to 2000 household formation.'
           if choices['rates'] == '2000' else '')
    )
    show_calculation(f'Projected household size, {year}', [
        (f'Actual household size, {base_year}', result.base['household_size'], SIZE, f"Population in households / occupied housing units ({sources['housing']})"),
        (f'Modeled household size, {base_year}', modeled_base, SIZE, f'{source}, always with {current} household formation rates'),
        (f'Modeled household size, {year}', size['modeled_household_size'], SIZE, f'{source}, with {rates} household formation rates'),
        (f'Change since {base_year}', size['ratio_to_base_year'], '{:.4f}', f'{year} modeled size / {base_year} modeled size'),
        (f'Projected household size, {year}', size['household_size'], SIZE, f'Actual {base_year} size x change since {base_year}'),
    ])
    change = f'Change since {base_year}'
    projected = renamed(result.household_size.loc[2040:], 'Year', **{
        'modeled_household_size': 'Modeled household size', 'ratio_to_base_year': change, 'household_size': 'Projected household size',
    })
    show_table('Projected household size by year', projected, SIZE, {change: '{:.4f}'})
    if choices['household_size_source'] == 'gma':
        st.caption('The GMA population by age is available every 5 years. Years in between are interpolated in a straight line.')
    show_code(2, calc.households_by_age, calc.household_size_by_year, calc.projected_household_size)


def step_3(inputs, choices, result):
    year, base, net = choices['year'], result.base, result.net_new
    base_year, sources = result.base_year, SOURCES[result.base_year]
    st.markdown(
        'The population projection is converted to households, then to housing units, with some extra units so that '
        f'there are enough vacant homes for people to move. The {base_year} supply is subtracted to get the new units needed.'
    )
    rows = [
        (f'Population, {year}', net['population_target'], WHOLE, f"Your selection ({choices['target_label']})"),
        ('Population in households', net['household_population'], WHOLE, f'Population x (1 - {net["gq_share"]:.2%} in group quarters, from step 1)'),
        (f'Households, {year}', net['households'], WHOLE, f'Population in households / {net["household_size"]:.3f} people per household (step 2)'),
        (f'Total units needed, {year}', net['units_needed'], WHOLE, f'Households / (1 - {net["vacancy_rate"]:.1%} target vacancy rate)'),
        (f'Housing units, {base_year}', base['total_units'], WHOLE, sources['housing']),
        ('Seasonal and migrant worker units', base['excluded_units'], WHOLE, f"{sources['acs']}. Seasonal, recreational and migrant worker units are not part of the supply"),
        (f'Housing supply, {base_year}', net['base_supply'], WHOLE, 'Housing units - seasonal and migrant worker units'),
        (f'Units needed beyond the {base_year} supply', net['supply_gap'], WHOLE, f'Total units needed - {base_year} supply'),
        (f'Households, {base_year}', net['base_households'], WHOLE, f'Calculated the same way, from the {base_year} population and household size'),
        ('Household growth', net['household_growth'], WHOLE, f'{year} households - {base_year} households'),
    ]
    if net['household_growth'] > 0 and net['supply_gap'] < 0:
        how = f'The {base_year} supply is already larger than the total needed, so this is household growth / (1 - target vacancy rate)'
    elif net['supply_gap'] <= 0:
        how = f'The {base_year} supply already covers the total needed and households do not grow, so none are needed'
    else:
        how = f'Units needed beyond the {base_year} supply'
    rows.append((f'Net new units needed, {base_year}-{year}', net['net_new_units'], WHOLE, how))
    show_calculation(f'Net new housing units, {base_year}-{year}', rows)
    if result.need['net_new_units'].sum() > net['net_new_units'] + len(result.need):
        st.info(
            'The units needed for renter cost burden and homelessness (steps 4 and 5) add up to more than this, so the '
            'total in Table 2 is raised to match them.'
        )
    show_code(3, calc.net_new_housing)


def step_4(inputs, choices, result):
    base, burden, base_year, sources = result.base, result.cost_burdened, result.base_year, SOURCES[result.base_year]
    st.markdown(
        'A household is cost-burdened if it spends more than 30% of its income on housing. This step estimates how many '
        'new units would let every cost-burdened renter move to a home they can afford. When a household moves into a '
        "new unit, its old home opens up for another cost-burdened household, so fewer new units are needed. This is "
        'called a vacancy chain.'
    )
    chas_total = burden['total_hh'].sum()
    show_table(
        f"a. Cost-burdened renters by income ({sources['chas']}, Table 8)",
        with_total(renamed(burden, 'Income (AMI)', total_hh='Households', renter_hh='Renters',
                           renter_cost_burden_over_30='Cost-burdened renters', cost_burdened_scaled=f'Scaled to {base_year}')),
    )
    st.caption(
        f"Scaled to {base_year} by {base['occupied_units'] / chas_total:.4f}: {base['occupied_units']:,.0f} occupied units in "
        f'{base_year} ({sources["housing"]}) / {chas_total:,.0f} CHAS households.'
    )

    show_table(
        f"b. Renter households by rent level (rows) and income (columns), {sources['chas']}, Table 15C",
        result.renters_by_rent.rename_axis('Rent level (AMI)').rename_axis(None, axis=1),
    )
    st.markdown(
        'Cost-burdened households are assumed to live in units that cost more than they can afford, so each column '
        'shows which kinds of units those households would leave.'
    )
    if result.statewide_rent_levels:
        st.info(
            f"CHAS shows no {choices['county']} County renters in higher-cost units for income level(s) "
            f"{', '.join(result.statewide_rent_levels)}, so statewide numbers are used in those columns."
        )

    show_table(
        f"c. Splitting rents above 80% AMI ({sources['pums']})",
        pums_table(inputs, choices, rental_80_100='80-100%', rental_100_120='100-120%', rental_over_120='>120%'), SHARE,
        {f'{result.base_year} housing units in county': WHOLE},
    )
    shares = result.pums_shares
    st.caption(
        'CHAS does not break down rents above 80% AMI, so Census survey records do. The table shows the share of all '
        'rentals in each Census survey area (PUMA) that touches the county. Weighted by housing units, rentals above 80% AMI are '
        f"{shares['rental_80_100']:.1%} at 80-100%, {shares['rental_100_120']:.1%} at 100-120% and {shares['rental_over_120']:.1%} above 120%."
    )

    show_table(
        'd. Units left behind: share by income of the household moving out (rows) and level the unit is affordable at (columns)',
        result.vacated_shares.rename_axis('Moving out (AMI)').rename_axis(None, axis=1), SHARE,
    )

    st.markdown(
        f"**e. The vacancy chain**\n\nThe need at each level is the cost-burdened households / (1 - {choices['vacancy_rate']:.1%} "
        f'target vacancy rate). New units are built in {calc.COST_BURDEN_STEPS} equal rounds. In each round, the units vacated by households '
        'moving into new units are taken off the remaining need at higher income levels, and building at a level stops once its '
        'need is met. Any 0-30% need left at the end is built too, and the units those households vacate replace new '
        'units at higher levels (the Final row).'
    )
    rounds = result.cost_burden_rounds
    labels = {'new_units': 'New units built', 'vacated_units': 'Vacated units that meet need', 'remaining_need': 'Need left after the round'}
    for tab, (name, label) in zip(st.tabs(list(labels.values())), labels.items()):
        with tab:
            table = rounds[name].rename_axis('Round').rename_axis(None, axis=1).rename(index=str)
            show_table(label, table if name == 'remaining_need' else with_total(table), '{:,.1f}')

    show_table(
        'f. New units needed to eliminate renter cost burden',
        with_total(renamed(result.cost_burden, 'Income (AMI)', cost_burdened_households='Cost-burdened renters',
                           vacated_units='Met by vacated units', new_units='New units needed')),
    )
    show_code(
        4, calc.cost_burdened_renters, calc.renters_by_rent_level, calc.pums_county_shares, calc.vacated_unit_shares,
        vacancy_chain.move_out_shares, calc.cost_burden_need, vacancy_chain.vacancy_chain,
    )


def step_5(inputs, choices, result):
    homeless = inputs.homelessness_psh_eh_2020.set_index('county_id').loc[choices['county_id'], 'homeless_households']
    st.markdown(
        f"{homeless:,.0f} housing units are needed for households experiencing homelessness in {choices['county']} County. "
        "This number is Commerce's 2020 estimate from the HAPT and isn't recalculated here. HAPT puts 90% of these units at 0-30% AMI and 10% at 30-50%."
    )
    show_table(
        'Units needed for households experiencing homelessness',
        with_total(renamed(result.homelessness, 'Income (% of AMI)', share='Share', new_units='New units needed')),
        formats={'Share': '{:.0%}'},
    )
    show_code(5, calc.homelessness_need)


def step_6(inputs, choices, result):
    need, net_new, sources = result.need, result.net_new['net_new_units'], SOURCES[result.base_year]
    baseline = need['cost_burden'].sum() + need['homelessness'].sum()
    st.markdown(
        'The units for renter cost burden and homelessness come first. The rest of the net new units are for population '
        'growth, and are split by the share of all households at each income level.'
    )
    show_table(
        f"Households by income ({sources['chas']}, Table 8)",
        with_total(renamed(
            result.cost_burdened.assign(share=lambda d: d['total_hh'] / d['total_hh'].sum()),
            'Income (% of AMI)', total_hh='Households', share='Share')),
        formats={'Share': SHARE},
    )
    show_table(
        f"Splitting households above 100% AMI ({sources['pums']})",
        pums_table(inputs, choices, households_over_100='All above 100%', households_100_120='100-120%'), SHARE,
        {f'{result.base_year} housing units in county': WHOLE},
    )
    st.caption(
        'Shares of all households in each Census survey area (PUMA) that touches the county. Weighted by housing units, '
        f"{result.pums_shares['households_100_120']:.1%} of households above 100% AMI are at 100-120%. The rest are above 120%."
    )
    show_calculation('Units for population growth', [
        ('Net new units needed', net_new, WHOLE, 'Step 3'),
        ('Units for renter cost burden', need['cost_burden'].sum(), WHOLE, 'Step 4'),
        ('Units for homelessness', need['homelessness'].sum(), WHOLE, 'Step 5'),
        ('Units for population growth', max(net_new - baseline, 0), WHOLE,
         'Net new units - cost burden - homelessness' if net_new >= baseline else 'Cost burden and homelessness already add up to more than the net new units, so none are left'),
    ])
    show_table(
        'Net new units by income level',
        with_total(renamed(need, 'Income (AMI)', cost_burden='Cost burden', homelessness='Homelessness',
                           household_share='Share', population_growth='Growth', net_new_units='Net new units')),
        formats={'Share': SHARE},
    )
    st.caption('Growth is the units for population growth x the share of households at that income level. Each number is rounded to whole units.')
    show_code(6, calc.pums_county_shares, calc.household_shares, calc.need_by_income)


def step_7(inputs, choices, result):
    supply, base_year, sources = result.supply, result.base_year, SOURCES[result.base_year]
    units = for_county(inputs.chas_units_by_affordability, choices['county_id'])
    st.markdown(
        'CHAS counts occupied and vacant homes by the income level they are affordable to. That gives the share of homes '
        f"at each level, which is applied to the county's {base_year} housing supply from step 3."
    )
    for tenure, levels, tables in [
        ('renter', calc.RENT_LEVELS, 'Tables 14B and 15C'),
        ('owner', ['0-50%', '>50-80%', '>80-100%', '>100%'], 'Tables 14A, 15A and 15B'),
    ]:
        table = units[units['tenure'] == tenure].set_index('affordability_level')[['units']].loc[levels]
        show_table(
            f"{tenure.capitalize()} units by affordability ({sources['chas']}, {tables})",
            with_total(renamed(table, 'Affordable at (% of AMI)', units='Units')),
        )
    show_table(
        f"Splitting owner units above 100% AMI ({sources['pums']})",
        pums_table(inputs, choices, owner_over_100='All above 100%', owner_100_120='100-120%'), SHARE,
        {f'{result.base_year} housing units in county': WHOLE},
    )
    shares = result.pums_shares
    st.caption(
        'Shares of all owner-occupied units in each Census survey area (PUMA) that touches the county. Weighted by '
        f"housing units, {shares['owner_100_120']:.1%} of owner units above 100% AMI are at 100-120%. Renter units "
        'above 80% AMI use the split in step 4c. Owner units at 0-50% AMI are all counted at 30-50%.'
    )
    show_table(
        f'{base_year} housing supply by income level',
        with_total(renamed(supply, 'Level (AMI)', renter_units='Renter (CHAS)', owner_units='Owner (CHAS)',
                           total_units='Total (CHAS)', share='Share', supply=f'{base_year} supply')),
        formats={'Share': SHARE},
    )
    show_code(7, calc.pums_county_shares, calc.supply_by_income)


def step_8(inputs, choices, result):
    year, base_year, target = choices['year'], result.base_year, result.psh_eh.loc['target']
    need_0_30 = result.need.loc['0-30%', 'net_new_units']
    existing = inputs.homelessness_psh_eh_2020.set_index('county_id').loc[choices['county_id']]
    st.markdown(
        "The need for permanent supportive housing (PSH) and emergency housing comes from Commerce's HAPT and isn't "
        'recalculated here. HAPT has numbers for the OFM low, medium and high populations. For a population in between, '
        'the need is interpolated in a straight line between the two closest series.'
    )
    if base_year != 2020:
        st.info(f"HAPT's numbers are for 2020. They are used for the {base_year} base year too, until newer ones are available.")
    series = SERIES
    if result.psh_eh_year != year:
        st.info(
            f"HAPT's numbers end in {result.psh_eh_year}, so the {result.psh_eh_year} need is used for {year}. It is the need at "
            f"REMI's {result.psh_eh_year} population."
        )
        series = SERIES | {'target': f'REMI, {result.psh_eh_year}'}
    show_table(
        f'Net new need, {result.psh_eh_year}',
        renamed(result.psh_eh.rename(index=series), 'Population projection', population='Population',
                psh_net_need='PSH units', eh_net_need='Emergency housing beds'),
    )
    capped = target['psh_net_need'] > need_0_30
    show_calculation('Splitting the 0-30% AMI need', [
        ('Net new units at 0-30% AMI', need_0_30, WHOLE, 'Step 6'),
        ('PSH', result.psh_net_need, WHOLE,
         f"Limited to the 0-30% need. The full PSH need is {target['psh_net_need']:,.0f}" if capped else 'From the table above'),
        ('Non-PSH', need_0_30 - result.psh_net_need, WHOLE, 'Net new units at 0-30% AMI - PSH'),
    ])
    show_calculation(f'{base_year} supply', [
        ('Supply at 0-30% AMI', result.supply.loc['0-30%', 'supply'], WHOLE, 'Step 7'),
        ('PSH beds', existing['psh_existing'], WHOLE, "Commerce's HAPT (2020)"),
        ('Non-PSH', result.summary.loc['base_supply', '0-30% Non-PSH'], WHOLE, 'Supply at 0-30% AMI - PSH beds'),
        ('Emergency housing beds', existing['eh_existing'], WHOLE, "Commerce's HAPT (2020)"),
    ])
    st.markdown(f'These are the last pieces of Table 2. Total future need is the {base_year} supply plus the net new need at each level.')
    show_code(8, calc.psh_eh_basis, calc.interpolated_need, calc.countywide_summary)


def pums_table(inputs, choices, **columns):
    """The county's PUMAs, with the PUMS share columns given."""
    df = for_county(inputs.pums_shares_by_puma, choices['county_id'])
    df = df.assign(PUMA=df['PUMA'].astype(str)).set_index('PUMA')
    return renamed(df, 'PUMA', housing_units=f"{choices['base_year']} housing units in county", **columns)


STEPS = {
    '1. Population and group quarters': step_1,
    '2. Household formation and household size': step_2,
    '3. Total net new housing need': step_3,
    '4. Renter cost burden': step_4,
    '5. Homelessness': step_5,
    '6. Net new need by income level': step_6,
    '7. Housing supply by income level': step_7,
    '8. Permanent supportive housing and emergency housing': step_8,
}


def steps_tab(inputs, choices, result):
    inputs = for_base_year(inputs, choices['base_year'])
    st.markdown(
        f"How the results for **{choices['county']} County, {choices['base_year']}-{choices['year']}** are calculated. Open a step to see its "
        'tables. They update with the selections in the sidebar. AMI is area median income. To download a table, '
        'point to it and use the download button at its top right.'
    )
    # The titles stay the same for every selection, so that open steps stay open
    for title, step in STEPS.items():
        with st.expander(title):
            step(inputs, choices, result)
    with st.expander('Code for all the steps together'):
        st.markdown(
            'This function runs every step in order. The full code and the notebooks that prepare the data are on '
            '[GitHub](https://github.com/psrc/HAPT-plus).'
        )
        st.code(inspect.getsource(calc.county_projection), language='python')
