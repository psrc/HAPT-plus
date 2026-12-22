"""HAPT+ calculations, from the cleaned source data to the projected housing need.

One function per step, each taking and returning small pandas tables for one county, so every
intermediate result can be shown. county_projection() runs all of them in order and is the best
place to start reading. The method follows Commerce's Housing for All Planning Tool (HAPT).

The projections can start from either base year, 2020 or 2025. The steps are the same; only the input
data differs, and for_base_year() picks it.

 1. Population and group quarters           starting_point, household_population_by_age
 2. Household formation and household size  households_by_age, household_size_by_year,
                                            projected_household_size
 3. Total net new housing need              net_new_housing
 4. Renter cost burden                      cost_burdened_renters, renters_by_rent_level,
                                            vacated_unit_shares, cost_burden_need
 5. Homelessness                            homelessness_need
 6. Need by income level                    pums_county_shares, household_shares, need_by_income
 7. Supply by income level                  supply_by_income
 8. PSH and emergency housing               psh_eh_basis, interpolated_need, then capped in county_projection

"Household formation rates" are also called headship rates: householders per person living in
households, by age.
"""

from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import pandas as pd

from hapt_plus.vacancy_chain import move_out_shares, vacancy_chain

BASE_YEARS = [2020, 2025]
PROJECTION_YEARS = list(range(2044, 2061))  # years offered in the tool
LAST_GMA_YEAR = 2050  # the GMA projections, and HAPT's PSH and emergency housing need, end here; REMI goes on
# Household formation rates: 'current' is the ACS 5-year data behind each base year, named by its last year
FORMATION_RATES = ['current', '2000']
CURRENT_RATES_YEAR = {2020: 2020, 2025: 2024}
VACANCY_RATE = 0.06  # HAPT's target vacancy rate

INCOME_LEVELS = ['0-30%', '>30-50%', '>50-80%', '>80-100%', '>100-120%', '>120%']  # % of AMI
CHAS_INCOME_LEVELS = ['0-30%', '>30-50%', '>50-80%', '>80-100%', '>100%']
RENT_LEVELS = ['0-30%', '>30-50%', '>50-80%', '>80%']
COST_BURDEN_STEPS = 25  # the vacancy chain builds 1/25 of the cost-burden need per step
HOMELESS_INCOME_SPLIT = {'0-30%': 0.9, '>30-50%': 0.1}  # share of homeless households at each level


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Inputs:
    """The tables in data/app, made by the notebooks in prep/. Each field is a file name.

    Tables with a base_year column have rows for each base year; for_base_year() picks one."""
    base_year_housing: pd.DataFrame  # population, group quarters and housing units
    population_by_age: pd.DataFrame  # by source: OFM GMA medium series (every 5 years) and REMI (every year)
    population_projections: pd.DataFrame  # OFM low, medium and high, VISION 2050 and REMI
    rates_by_age: pd.DataFrame  # statewide group quarters and household formation rates
    chas_cost_burden: pd.DataFrame  # CHAS Table 8
    chas_rent_by_income: pd.DataFrame  # CHAS Table 15C
    chas_units_by_affordability: pd.DataFrame  # CHAS Tables 14A-15C
    pums_shares_by_puma: pd.DataFrame  # splits of the highest CHAS income levels
    homelessness_psh_eh_2020: pd.DataFrame  # from HAPT
    psh_eh_net_need: pd.DataFrame  # from HAPT


def load_inputs(data_dir):
    return Inputs(**{f.name: pd.read_csv(Path(data_dir) / f'{f.name}.csv') for f in fields(Inputs)})


def for_base_year(inputs, base_year):
    """The inputs with only the rows for one base year. Tables without a base_year column are the same for both."""
    def pick(table):
        if 'base_year' not in table:
            return table
        return table[table['base_year'] == base_year].drop(columns='base_year')

    return Inputs(**{f.name: pick(getattr(inputs, f.name)) for f in fields(Inputs)})


def for_county(table, county_id):
    return table[table['county_id'] == county_id].drop(columns='county_id')


def round_units(x):
    """Round to whole units like Excel, with halves away from zero (pandas rounds them to even)."""
    return np.sign(x) * np.floor(np.round(np.abs(x), 9) + 0.5)


# ---------------------------------------------------------------------------
# 1. Population and group quarters
# ---------------------------------------------------------------------------

def starting_point(housing):
    """Households, household size, group quarters share and housing supply in the base year.

    housing: the county's row of base_year_housing."""
    household_population = housing['population'] - housing['gq_pop']
    household_size = household_population / housing['occupied_units']
    # The share used for projections leaves out other noninstitutional group quarters, much of
    # which is people in shelters, so that their housing need is counted
    gq_share = (housing['gq_pop'] - housing['gq_other_inst']) / housing['population']
    return pd.Series({
        'population': housing['population'],
        'gq_population': housing['gq_pop'],
        'household_population': household_population,
        'occupied_units': housing['occupied_units'],
        'household_size': household_size,
        'gq_other_noninstitutional': housing['gq_other_inst'],
        'gq_share': gq_share,
        'households': housing['population'] * (1 - gq_share) / household_size,
        'total_units': housing['total_units'],
        'excluded_units': housing['excluded_units'],  # seasonal, recreational and migrant worker units
        'supply': housing['total_units'] - housing['excluded_units'],
    })


def household_population_by_age(population_by_age, rates_by_age):
    """People living in households, by year and age."""
    df = population_by_age.merge(rates_by_age[['age', 'gq_rate']], on='age', how='left')
    df['gq_population'] = df['population'] * df['gq_rate']
    df['household_population'] = df['population'] - df['gq_population']
    return df


# ---------------------------------------------------------------------------
# 2. Household formation and household size
# ---------------------------------------------------------------------------

def households_by_age(household_population, rates_by_age, formation_rates):
    """Households by year and age: people in households times the household formation rate.

    formation_rates: 'current' or '2000'."""
    rates = rates_by_age[['age', f'formation_rate_{formation_rates}']].set_axis(['age', 'formation_rate'], axis=1)
    df = household_population.merge(rates, on='age', how='left')
    df['households'] = df['household_population'] * df['formation_rate']
    return df


def household_size_by_year(households):
    """Modeled household size by year, from households_by_age()."""
    df = households.groupby('year')[['household_population', 'households']].sum()
    df['household_size'] = df['household_population'] / df['households']
    return df


def projected_household_size(modeled, modeled_current_rates, household_size, base_year):
    """Projected household size: the actual size in the base year, scaled by the modeled change since then.

    modeled: household_size_by_year() with the chosen household formation rates.
    modeled_current_rates: the same with current rates. The change is always measured from its base
    year value, so choosing 2000 rates shows a return to 2000 household formation.

    The modeled sizes are every 5 years with the GMA projections; years in between are
    interpolated linearly. With REMI they are every year."""
    df = pd.DataFrame({'modeled_household_size': modeled['household_size']})
    df['ratio_to_base_year'] = df['modeled_household_size'] / modeled_current_rates.loc[base_year, 'household_size']
    df['household_size'] = household_size * df['ratio_to_base_year']
    return df.reindex(range(base_year, df.index.max() + 1)).interpolate(method='index')


# ---------------------------------------------------------------------------
# 3. Total net new housing need
# ---------------------------------------------------------------------------

def net_new_housing(population_target, base, household_size, vacancy_rate):
    """Total net new housing units needed for the population target.

    base: starting_point(). household_size: projected household size in the projection year."""
    household_population = population_target * (1 - base['gq_share'])
    households = household_population / household_size
    units_needed = households / (1 - vacancy_rate)
    household_growth = households - base['households']
    supply_gap = units_needed - base['supply']

    if household_growth > 0 and supply_gap < 0:
        # The base year supply already exceeds the total needed, but households grow: the need is the
        # household growth plus vacant units
        net_new_units = household_growth / (1 - vacancy_rate)
    else:
        net_new_units = max(supply_gap, 0)

    return pd.Series({
        'population_target': population_target,
        'gq_share': base['gq_share'],
        'household_population': household_population,
        'household_size': household_size,
        'households': households,
        'base_households': base['households'],
        'household_growth': household_growth,
        'vacancy_rate': vacancy_rate,
        'units_needed': units_needed,
        'base_supply': base['supply'],
        'supply_gap': supply_gap,
        'net_new_units': net_new_units,
    })


# ---------------------------------------------------------------------------
# 4. Renter cost burden
# ---------------------------------------------------------------------------

def cost_burdened_renters(chas_cost_burden, occupied_units):
    """Cost-burdened renter households by income level, scaled from the CHAS years to the base year."""
    df = chas_cost_burden.set_index('income_level').loc[CHAS_INCOME_LEVELS]
    df = df[['total_hh', 'renter_hh', 'renter_cost_burden_over_30']]
    scale = occupied_units / df['total_hh'].sum()
    df['cost_burdened_scaled'] = round_units(df['renter_cost_burden_over_30'] * scale)
    return df


def renters_by_rent_level(chas_rent_by_income, county_id):
    """Renter households by rent affordability (rows) and household income (columns).

    Cost-burdened households are assumed to live in units priced above their income level. In a
    few small counties CHAS has no such renters at some income level; the statewide column is
    used there. Returns the table and the income levels filled this way."""
    def to_table(df):
        return (
            df.pivot_table(index='rent_level', columns='income_level', values='renter_hh', aggfunc='sum')
            .reindex(index=RENT_LEVELS, columns=CHAS_INCOME_LEVELS, fill_value=0).astype(float)
        )

    county = to_table(chas_rent_by_income[chas_rent_by_income['county_id'] == county_id])
    state = to_table(chas_rent_by_income)
    filled = []
    for i, level in enumerate(CHAS_INCOME_LEVELS[:-1]):  # the >100% level vacates no units
        rents_above = RENT_LEVELS[min(i + 1, 3):]
        if county.loc[rents_above, level].sum() == 0:
            county[level] = state[level]
            filled.append(level)
    return county, filled


def vacated_unit_shares(renters, pums_shares):
    """Share of the units vacated by households at each income level (rows) that are affordable
    at each level (columns). PUMS splits the >80% rents."""
    over_80 = pums_shares[['rental_80_100', 'rental_100_120', 'rental_over_120']]
    return pd.DataFrame(
        move_out_shares(renters.to_numpy(), over_80.to_numpy(dtype=float)),
        index=CHAS_INCOME_LEVELS, columns=CHAS_INCOME_LEVELS,
    )


def cost_burden_need(cost_burdened, vacated_shares, vacancy_rate):
    """New units needed to eliminate renter cost burden, by income level.

    Each household that moves into a new unit vacates its old one, which houses another
    cost-burdened household. See vacancy_chain.vacancy_chain() for the rules. CHAS does not split
    households above 100% AMI; their need is counted at 100-120%.

    Returns the need, and the new units, vacated units and remaining need in each round."""
    new_units, vacated, history = vacancy_chain(
        cost_burdened['cost_burdened_scaled'].to_numpy(), vacated_shares.to_numpy(), vacancy_rate, COST_BURDEN_STEPS
    )
    levels = pd.Index(INCOME_LEVELS[:-1], name='income_level')
    need = pd.DataFrame({
        'cost_burdened_households': cost_burdened['cost_burdened_scaled'].to_numpy(),
        'new_units': round_units(new_units),
        'vacated_units': round_units(vacated),
    }, index=levels).reindex(INCOME_LEVELS, fill_value=0)
    rounds = pd.concat({
        name: pd.DataFrame(
            [step[i] for step in history], columns=levels,
            index=pd.Index([*range(1, COST_BURDEN_STEPS + 1), 'Final'], name='round'),
        )
        for i, name in enumerate(['new_units', 'vacated_units', 'remaining_need'])
    }, axis=1)
    return need, rounds


# ---------------------------------------------------------------------------
# 5. Homelessness
# ---------------------------------------------------------------------------

def homelessness_need(homeless_households):
    """Units needed for households experiencing homelessness, by income level."""
    df = pd.DataFrame({'share': pd.Series(HOMELESS_INCOME_SPLIT).reindex(INCOME_LEVELS, fill_value=0)})
    df['new_units'] = round_units(homeless_households * df['share'])
    return df.rename_axis('income_level')


# ---------------------------------------------------------------------------
# 6. Need by income level
# ---------------------------------------------------------------------------

def pums_county_shares(pums_shares_by_puma):
    """County splits of the highest CHAS levels, from the county's PUMAs.

    PUMAs are averaged using their housing units in the county as weights."""
    weights = pums_shares_by_puma['housing_units'] / pums_shares_by_puma['housing_units'].sum()
    average = pums_shares_by_puma.drop(columns=['PUMA', 'housing_units']).mul(weights, axis=0).sum()
    rentals_over_80 = average[['rental_80_100', 'rental_100_120', 'rental_over_120']]
    return pd.concat([
        rentals_over_80 / rentals_over_80.sum(),  # of rentals above 80% AMI
        pd.Series({
            # of households, and of owner units, above 100% AMI
            'households_100_120': average['households_100_120'] / average['households_over_100'],
            'owner_100_120': average['owner_100_120'] / average['owner_over_100'],
        }),
    ])


def household_shares(chas_cost_burden, pums_shares):
    """Share of all households at each income level. PUMS splits those above 100% AMI at 120%."""
    households = chas_cost_burden.set_index('income_level')['total_hh'].loc[CHAS_INCOME_LEVELS]
    share = households / households.sum()
    over_100 = share.pop('>100%')
    share['>100-120%'] = over_100 * pums_shares['households_100_120']
    share['>120%'] = over_100 * (1 - pums_shares['households_100_120'])
    return share.rename('household_share')


def need_by_income(net_new_units, cost_burden, homelessness, household_share):
    """Net new units by income level and reason. What is left of the total after cost burden and
    homelessness is split by the share of households at each level."""
    df = pd.DataFrame({'cost_burden': cost_burden['new_units'], 'homelessness': homelessness['new_units']})
    remaining = max(net_new_units - df.sum().sum(), 0)
    df['household_share'] = household_share
    df['population_growth'] = round_units(household_share * remaining)
    df['net_new_units'] = df['cost_burden'] + df['homelessness'] + df['population_growth']
    return df


# ---------------------------------------------------------------------------
# 7. Supply by income level
# ---------------------------------------------------------------------------

def supply_by_income(chas_units, pums_shares, base_supply):
    """Base year housing supply by the income level it is affordable to.

    CHAS gives the share at each level, which is applied to the base year supply. Owner units at 0-50%
    AMI all count as 30-50%. PUMS splits renter units above 80% and owner units above 100%."""
    units = chas_units.set_index(['tenure', 'affordability_level'])['units']
    renter, owner = units['renter'], units['owner']
    df = pd.DataFrame({
        'renter_units': {
            '0-30%': renter['0-30%'],
            '>30-50%': renter['>30-50%'],
            '>50-80%': renter['>50-80%'],
            '>80-100%': renter['>80%'] * pums_shares['rental_80_100'],
            '>100-120%': renter['>80%'] * pums_shares['rental_100_120'],
            '>120%': renter['>80%'] * pums_shares['rental_over_120'],
        },
        'owner_units': {
            '0-30%': 0,
            '>30-50%': owner['0-50%'],
            '>50-80%': owner['>50-80%'],
            '>80-100%': owner['>80-100%'],
            '>100-120%': owner['>100%'] * pums_shares['owner_100_120'],
            '>120%': owner['>100%'] * (1 - pums_shares['owner_100_120']),
        },
    }).rename_axis('income_level')
    df['total_units'] = df['renter_units'] + df['owner_units']
    df['share'] = df['total_units'] / df['total_units'].sum()
    df['supply'] = df['share'] * base_supply
    return df


# ---------------------------------------------------------------------------
# 8. PSH and emergency housing
# ---------------------------------------------------------------------------

def interpolated_need(population_target, population, psh_eh_net_need):
    """Net new PSH units and emergency housing (EH) beds at the population target, interpolated
    linearly between the two OFM series on either side of it.

    population and psh_eh_net_need are indexed by series ('low', 'medium', 'high'). The needs come
    from HAPT; they depend on the population target but not on the total housing need."""
    lower, upper = ('low', 'medium') if population_target <= population['medium'] else ('medium', 'high')
    weight = (population_target - population[lower]) / (population[upper] - population[lower])
    df = psh_eh_net_need.loc[[lower, upper], ['psh_net_need', 'eh_net_need']].astype(float)
    df.loc['target'] = round_units(df.loc[lower] + (df.loc[upper] - df.loc[lower]) * weight)
    df.insert(0, 'population', [population[lower], population[upper], population_target])
    return df


def psh_eh_basis(population_projections, year, population_target):
    """Year and population the PSH and emergency housing need is looked up for.

    HAPT's numbers end in 2050. Later years, which only have the REMI projection, use the 2050
    need at REMI's 2050 population. population_projections is indexed by series and year."""
    if year <= LAST_GMA_YEAR:
        return year, population_target
    return LAST_GMA_YEAR, population_projections['remi', LAST_GMA_YEAR]


# ---------------------------------------------------------------------------
# Results table
# ---------------------------------------------------------------------------

def countywide_summary(need, supply, total_supply, psh_net_need, eh_net_need, psh_existing, eh_existing):
    """Table 2: total future need, base year supply and net new need by income level. The 0-30% level
    is split into PSH and everything else."""
    levels = INCOME_LEVELS[1:]
    net_new = pd.Series({
        'Total': need.sum(),
        '0-30% Non-PSH': need['0-30%'] - psh_net_need,
        '0-30% PSH': psh_net_need,
        **need[levels],
        'Emergency Housing': eh_net_need,
    })
    base_supply = pd.Series({
        'Total': total_supply,
        '0-30% Non-PSH': round_units(supply['0-30%'] - psh_existing),
        '0-30% PSH': psh_existing,
        **round_units(supply[levels]),
        'Emergency Housing': eh_existing,
    })
    total = net_new + base_supply
    # The total adds up the rounded income levels, as in HAPT
    total['Total'] = total.drop(['Total', 'Emergency Housing']).sum()
    return pd.DataFrame({'total_future_need': total, 'base_supply': base_supply, 'net_new_need': net_new}).T


# ---------------------------------------------------------------------------
# All steps
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Projection:
    """Results of every step for one county, in order."""
    base_year: int
    base: pd.Series
    household_population: pd.DataFrame
    households: pd.DataFrame
    modeled_household_size: pd.DataFrame
    modeled_household_size_current_rates: pd.DataFrame
    household_size: pd.DataFrame
    net_new: pd.Series
    pums_shares: pd.Series
    cost_burdened: pd.DataFrame
    renters_by_rent: pd.DataFrame
    statewide_rent_levels: list  # income levels where statewide renters were used
    vacated_shares: pd.DataFrame
    cost_burden: pd.DataFrame
    cost_burden_rounds: pd.DataFrame
    homelessness: pd.DataFrame
    need: pd.DataFrame
    supply: pd.DataFrame
    psh_eh_year: int  # 2050 for later years
    psh_eh: pd.DataFrame
    psh_net_need: float  # after the cap
    summary: pd.DataFrame  # Table 2


def county_projection(
    inputs, county_id, year, population_target, formation_rates='current', vacancy_rate=VACANCY_RATE,
    household_size_source='gma', base_year=2020,
):
    """Run every step for one county.

    population_target: between the OFM low and high series through 2050. Later years only have REMI.
    formation_rates: 'current' or '2000' household formation rates.
    household_size_source: 'gma' or 'remi', the population by age used for projected household size.
    REMI covers King, Kitsap, Pierce and Snohomish.
    base_year: 2020 or 2025, the year the housing need is counted from."""
    inputs = for_base_year(inputs, base_year)
    population = for_county(inputs.population_projections, county_id).set_index(['scenario', 'year'])['population']
    if year <= LAST_GMA_YEAR:
        if not population['low', year] <= population_target <= population['high', year]:
            raise ValueError('The population target must be between the OFM low and high projections.')
    elif household_size_source != 'remi' or population_target != population.get(('remi', year)):
        raise ValueError(f'Years after {LAST_GMA_YEAR} need the REMI population and household size.')

    # 1. Population and group quarters
    # The starting point is the same with either household size source
    base = starting_point(inputs.base_year_housing.set_index('county_id').loc[county_id])
    population_by_age = for_county(inputs.population_by_age, county_id)
    population_by_age = population_by_age[
        (population_by_age['source'] == household_size_source) & (population_by_age['year'] >= base_year)
    ]
    household_population = household_population_by_age(population_by_age, inputs.rates_by_age)

    # 2. Household formation and household size
    households = households_by_age(household_population, inputs.rates_by_age, formation_rates)
    modeled = household_size_by_year(households)
    modeled_current_rates = household_size_by_year(households_by_age(household_population, inputs.rates_by_age, 'current'))
    household_size = projected_household_size(modeled, modeled_current_rates, base['household_size'], base_year)

    # 3. Total net new housing need
    net_new = net_new_housing(population_target, base, household_size.loc[year, 'household_size'], vacancy_rate)

    # 4. Renter cost burden
    chas = for_county(inputs.chas_cost_burden, county_id)
    pums_shares = pums_county_shares(for_county(inputs.pums_shares_by_puma, county_id))
    cost_burdened = cost_burdened_renters(chas, base['occupied_units'])
    renters_by_rent, statewide_rent_levels = renters_by_rent_level(inputs.chas_rent_by_income, county_id)
    vacated_shares = vacated_unit_shares(renters_by_rent, pums_shares)
    cost_burden, cost_burden_rounds = cost_burden_need(cost_burdened, vacated_shares, vacancy_rate)

    # 5. Homelessness. These numbers, and the PSH and emergency housing ones in step 8, are HAPT's
    # 2020 estimates with either base year
    homeless = inputs.homelessness_psh_eh_2020.set_index('county_id').loc[county_id]
    homelessness = homelessness_need(homeless['homeless_households'])

    # 6. Need by income level
    need = need_by_income(net_new['net_new_units'], cost_burden, homelessness, household_shares(chas, pums_shares))

    # 7. Supply by income level
    supply = supply_by_income(for_county(inputs.chas_units_by_affordability, county_id), pums_shares, base['supply'])

    # 8. PSH and emergency housing. PSH is part of the 0-30% need, so it can't be larger
    hapt_need = for_county(inputs.psh_eh_net_need, county_id)
    psh_eh_year, psh_eh_population = psh_eh_basis(population, year, population_target)
    hapt_need = hapt_need[hapt_need['year'] == psh_eh_year].set_index('scenario')
    psh_eh = interpolated_need(psh_eh_population, population.xs(psh_eh_year, level='year'), hapt_need)
    psh_net_need = min(psh_eh.loc['target', 'psh_net_need'], need.loc['0-30%', 'net_new_units'])

    summary = countywide_summary(
        need['net_new_units'], supply['supply'], base['supply'],
        psh_net_need, psh_eh.loc['target', 'eh_net_need'], homeless['psh_existing'], homeless['eh_existing'],
    )
    return Projection(
        base_year=base_year,
        base=base,
        household_population=household_population,
        households=households,
        modeled_household_size=modeled,
        modeled_household_size_current_rates=modeled_current_rates,
        household_size=household_size,
        net_new=net_new,
        pums_shares=pums_shares,
        cost_burdened=cost_burdened,
        renters_by_rent=renters_by_rent,
        statewide_rent_levels=statewide_rent_levels,
        vacated_shares=vacated_shares,
        cost_burden=cost_burden,
        cost_burden_rounds=cost_burden_rounds,
        homelessness=homelessness,
        need=need,
        supply=supply,
        psh_eh_year=psh_eh_year,
        psh_eh=psh_eh,
        psh_net_need=psh_net_need,
        summary=summary,
    )


def add_up_counties(inputs, county_ids, year, series, formation_rates='current', vacancy_rate=VACANCY_RATE,
                    household_size_source='gma', base_year=2020):
    """Table 2 for a group of counties: every county is calculated on its own, then the results are added up.

    series: a population series all the counties have in that year, e.g. 'medium'.
    household_size_source: 'remi' is used for the counties in the REMI forecast, and 'gma' for the rest.

    Returns the total, and a table by county with its population, and its net new PSH need before and
    after the cap. Each county is rounded to whole units first, so the total matches the county tables."""
    population = inputs.population_projections.set_index(['scenario', 'year', 'county_id'])['population'].sort_index().loc[series, year]
    remi = inputs.population_by_age.query("source == 'remi'")['county_id'].unique()
    summaries, counties = [], {}
    for county_id in county_ids:
        source = household_size_source if county_id in remi else 'gma'
        result = county_projection(
            inputs, county_id, year, population[county_id], formation_rates, vacancy_rate, source, base_year,
        )
        summaries.append(result.summary.round())
        counties[county_id] = {
            'population': population[county_id],
            'psh_net_need': result.psh_net_need,
            'psh_net_need_uncapped': result.psh_eh.loc['target', 'psh_net_need'],
        }
    return sum(summaries), pd.DataFrame.from_dict(counties, orient='index')
