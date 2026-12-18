"""Vacancy-chain model for housing needed to eliminate renter cost burden.

Reproduces the "ECB Model" sheet of Commerce's Housing Needs Assessment Tool (HAPT / HNAT, 2022).
New units are built for cost-burdened renter households in equal steps (one per year). Each
household that moves into a new unit vacates its old one, which houses a cost-burdened household
at that unit's income level and reduces the new production needed there.

Income levels are 0-30%, >30-50%, >50-80%, >80-100% and >100-120% of AMI (index 0-4); CHAS counts
all cost-burdened households above 100% AMI in the last one.

Inputs:
- CHAS Table 15C: renter-occupied units with complete kitchen and plumbing by rent affordability (0-30%, 30-50%, 50-80%, >80%) and
  occupant income. The column for an income level gives the rent levels of the units its
  cost-burdened households vacate; cost-burdened households are assumed to live in units priced
  above their own income band.
- PUMS rental units: Table 15C stops at >80%, so PUMS splits those units into 80-100%, 100-120%
  and 120%+. Units at 120%+ count toward the >100-120% level.
"""

import numpy as np
import pandas as pd

# HUD household-size adjustment to the 4-person median, for 1 to 8 people
HOUSEHOLD_SIZE_FACTORS = [0.70, 0.80, 0.90, 1.00, 1.08, 1.16, 1.24, 1.32]
PEOPLE_PER_BEDROOM = 1.5  # household size assumed for a unit, per bedroom; 1 person for a studio

OVER_80_LEVELS = ['80-100%', '100-120%', '>120%']


def _limit_for_bedrooms(limits_by_size, county_id, bedrooms):
    """Income limit for each unit: the limit for 1.5 people per bedroom (1 for a studio),
    averaging the two nearest household sizes.

    limits_by_size: income limits by county_id (rows) and household size 1-8 (columns, in order)."""
    people = (bedrooms * PEOPLE_PER_BEDROOM).clip(1, 8).to_numpy()
    limits = limits_by_size.reindex(county_id).to_numpy(dtype=float)
    rows = np.arange(len(limits))
    lower = np.floor(people).astype(int) - 1
    upper = np.ceil(people).astype(int) - 1
    return (limits[rows, lower] + limits[rows, upper]) / 2


def _limits_by_size(income_limits):
    """Median-based and published 80% income limits by county_id, for household sizes 1-8."""
    median = income_limits['median_family_income']
    median_by_size = pd.DataFrame({i: median * f for i, f in enumerate(HOUSEHOLD_SIZE_FACTORS, 1)})
    return median_by_size, income_limits[[f'l80_{i}' for i in range(1, 9)]]


def _hapt_households(pums):
    """Occupied units the HAPT PUMS analysis keeps: positive income, up to 8 people and up to 5
    bedrooms."""
    return pums[
        pums['TEN'].notna() & (pums['WGTP'] > 0)
        & (pums['HINCP'] > 0) & (pums['NP'] <= 8) & (pums['BDSP'] <= 5)
    ]


def _county_average(puma_shares, pums):
    """Average PUMA shares to counties, weighted by 2020 Census housing units."""
    units = pums.groupby(['county_id', 'PUMA'])['units_2020'].first().reindex(puma_shares.index)
    total = units.groupby('county_id').sum()
    return puma_shares.mul(units, axis=0).groupby('county_id').sum().div(total, axis=0)


def rental_shares_over_80(pums, income_limits):
    """Share of renter-occupied units with rents affordable above 80% AMI at 80-100%, 100-120%
    and >120% AMI, by county.

    pums: PUMS housing records with county_id, PUMA, TEN, GRNTP, ADJHSG, BDSP, NP, HINCP, WGTP and
    units_2020 (2020 Census housing units in that part of the county). A record can appear once
    for each county its PUMA covers.
    income_limits: HUD income limits by county_id, in the PUMS dollar year, with
    median_family_income (4-person) and the published 80% limits l80_1 to l80_8.

    A unit's rent is affordable at the AMI level where 30% of that income (adjusted for the
    number of bedrooms) covers its gross rent. The 80% level is HUD's published limit, which has
    caps and floors and so can differ from 80% of the median; 100% and 120% are ratios of the
    median. Where the 80% limit is above the median, there are no 80-100% units.

    County shares average the shares of the county's PUMAs, weighted by 2020 housing units.
    Households with zero or negative income, 9 or more people, or 6 or more bedrooms are left out.
    The HAPT spreadsheet's PUMS analysis is not in the workbook; these rules were inferred from its
    'PUMS2018_counties' sheet, which they reproduce to within about 0.1 percentage points."""
    occupied = _hapt_households(pums)

    rentals = occupied[(occupied['TEN'] == 3) & occupied['GRNTP'].notna()]
    median_by_size, l80_by_size = _limits_by_size(income_limits)
    bedrooms = rentals['BDSP']
    ami_80 = _limit_for_bedrooms(l80_by_size, rentals['county_id'], bedrooms)
    ami_100 = _limit_for_bedrooms(median_by_size, rentals['county_id'], bedrooms)

    # Income at which the gross rent is 30% of income. ADJHSG carries six implied decimals.
    income = (rentals['GRNTP'] * rentals['ADJHSG'] / 1e6 * 12 / 0.3).to_numpy()
    over_80 = income > ami_80
    level = np.select(
        [over_80 & (income <= ami_100), over_80 & (income <= 1.2 * ami_100), over_80],
        OVER_80_LEVELS, default='0-80%',
    )
    units = (
        rentals['WGTP'].groupby([rentals['county_id'], rentals['PUMA'], level]).sum()
        .unstack(fill_value=0).reindex(columns=['0-80%', *OVER_80_LEVELS], fill_value=0)
    )
    puma_shares = units.div(units.sum(axis=1), axis=0)[OVER_80_LEVELS]
    county = _county_average(puma_shares, occupied)
    return county.div(county.sum(axis=1), axis=0)


def owner_share_100_to_120(pums, income_limits, value_to_income):
    """Share of the owner-occupied units with values affordable above 100% AMI that are at
    100-120% AMI, by county.

    pums, income_limits: as for rental_shares_over_80, with the home value (VALP) in pums.
    value_to_income: home value that is affordable per dollar of income.

    As in household_share_100_to_120, the 100% level is never below HUD's published 80% limit.
    Units are filtered and PUMAs weighted as in rental_shares_over_80; with a ratio of 3.36, it
    reproduces the HAPT 'PUMS2018_counties' sheet."""
    occupied = _hapt_households(pums)
    owned = occupied[occupied['TEN'].isin([1, 2]) & occupied['VALP'].notna()]
    median_by_size, l80_by_size = _limits_by_size(income_limits)
    ami_80 = _limit_for_bedrooms(l80_by_size, owned['county_id'], owned['BDSP'])
    ami_100 = _limit_for_bedrooms(median_by_size, owned['county_id'], owned['BDSP'])

    # ADJHSG carries six implied decimals.
    income = (owned['VALP'] * owned['ADJHSG'] / 1e6 / value_to_income).to_numpy()
    over_100 = income > np.maximum(ami_100, ami_80)
    puma = [owned['county_id'], owned['PUMA']]
    weight = owned['WGTP']
    puma_shares = pd.DataFrame({
        'over_100': (weight * over_100).groupby(puma).sum(),
        '100-120%': (weight * (over_100 & (income <= 1.2 * ami_100))).groupby(puma).sum(),
    }).div(weight.groupby(puma).sum(), axis=0)
    county = _county_average(puma_shares, occupied)
    return county['100-120%'] / county['over_100']


def household_share_100_to_120(pums, income_limits):
    """Share of the households above 100% AMI that are at 100-120% AMI, by county.

    pums, income_limits: as for rental_shares_over_80, with ADJINC in pums.

    Household income is compared to the limits for its household size. 100% and 120% are ratios of
    the median, but the 100% level is never below HUD's published 80% limit, which is above the
    median in a few counties. Households are filtered and PUMAs weighted as in
    rental_shares_over_80; reproduces the HAPT 'PUMS2018_counties' sheet."""
    households = _hapt_households(pums)
    median_by_size, l80_by_size = _limits_by_size(income_limits)
    rows, size = np.arange(len(households)), households['NP'].to_numpy(dtype=int) - 1
    ami_100 = median_by_size.reindex(households['county_id']).to_numpy(dtype=float)[rows, size]
    ami_80 = l80_by_size.reindex(households['county_id']).to_numpy(dtype=float)[rows, size]

    # ADJINC carries six implied decimals.
    income = (households['HINCP'] * households['ADJINC'] / 1e6).to_numpy()
    over_100 = income > np.maximum(ami_100, ami_80)
    puma = [households['county_id'], households['PUMA']]
    weight = households['WGTP']
    puma_shares = pd.DataFrame({
        'over_100': (weight * over_100).groupby(puma).sum(),
        '100-120%': (weight * (over_100 & (income <= 1.2 * ami_100))).groupby(puma).sum(),
    }).div(weight.groupby(puma).sum(), axis=0)
    county = _county_average(puma_shares, households)
    return county['100-120%'] / county['over_100']


def move_out_shares(m, over_80_split):
    """5x5 array: share of the units vacated by cost-burdened households at income level k
    (rows) that are affordable at level r (columns).

    m: 4x5 Table 15C array of renter households; rows are rent levels (0-30%, 30-50%, 50-80%,
    >80%), columns are occupant income levels.
    over_80_split: shares of >80% rentals at 80-100%, 100-120% and >120% AMI.

    Households vacate units in rent levels above their own income band. An income level with no
    renters in those units vacates nothing."""
    split = np.asarray(over_80_split, dtype=float)
    # Rent levels 0-30, 30-50, 50-80, 80-100, 100-120 and 120+
    rents = np.vstack([m[:3], np.outer(split, m[3])])
    shares = np.zeros((5, 5))
    for k in range(4):
        above = np.zeros(6)
        above[k + 1:] = rents[k + 1:, k]
        if above.sum() == 0:
            continue
        above /= above.sum()
        shares[k] = [above[0], above[1], above[2], above[3], above[4] + above[5]]
    return shares


def vacancy_chain(cost_burden_hh, shares, vacancy_rate, steps=25):
    """New production and vacated units that address need, by income level.

    cost_burden_hh: cost-burdened renter households at each of the five income levels.
    shares: move_out_shares() array.

    Follows the HAPT spreadsheet:
    - The need at each level is cost_burden_hh / (1 - vacancy_rate) units; 1/steps of it is built
      each step.
    - Only households moving into new units vacate units; a household moving into a vacated
      unit does not vacate one in turn. Each vacated unit counts in full against the need at
      its level.
    - When a level's remaining need gets small, its step is reduced (the spreadsheet's
      "cost burden adjustment range" rules), and it stops building once a step is reduced.
    - 0-30% building stops once no need remains at higher levels; the rest of its need is still
      built, and the units those households vacate are taken off the higher levels' production.
    """
    need = np.asarray(cost_burden_hh, dtype=float) / (1 - vacancy_rate)
    base = need / steps                             # units built per step
    from_lower = base @ shares                      # units vacated per step by lower levels
    full_step = base + from_lower
    low, high = 2 * from_lower, base + 2 * from_lower

    built = base.copy()
    vacated = built @ shares
    remaining = np.maximum(need - built - vacated, 0)
    total_built, total_vacated = built.copy(), vacated.copy()

    for _ in range(steps - 1):
        prev = built
        built = np.zeros(5)
        vacated = np.zeros(5)
        after = np.zeros(5)

        # 0-30%: no units are vacated at this level
        if prev[0] == base[0] and prev[0] != 0 and remaining[1:].sum() > 0:
            built[0] = base[0]
        after[0] = remaining[0] - built[0]

        for r in range(1, 5):
            h = remaining[r]
            if prev[r] != base[r] or prev[r] == 0:
                built[r] = 0
            elif low[r] <= h <= high[r]:
                built[r] = h - 2 * from_lower[r]
            elif from_lower[r] <= h < full_step[r]:
                built[r] = max(h - from_lower[r], 0)
            elif h < from_lower[r]:
                built[r] = 0
            elif 0 < h < base[r]:
                built[r] = h
            else:
                built[r] = base[r]
            if built[r] == 0:
                vacated[r] = h      # the remaining need is met by vacated units
            else:
                vacated[r] = built[:r] @ shares[:r, r]
                after[r] = h - vacated[r] - built[r]

        total_built += built
        total_vacated += vacated
        remaining = after

    # Leftover 0-30% need is built; its vacated units reduce production at the higher levels
    leftover_vacated = remaining[0] * shares[0]
    total_built[0] += remaining[0]
    production = np.maximum(total_built - leftover_vacated, 0)
    return production, total_vacated + leftover_vacated
