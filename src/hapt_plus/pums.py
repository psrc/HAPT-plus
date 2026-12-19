"""PUMS shares used to split the highest CHAS income levels, by PUMA.

CHAS stops at >80% AMI for rents and >100% AMI for incomes and home values. The ACS PUMS records
split those levels further. The HAPT spreadsheet's PUMS analysis is not in the workbook; these
rules were inferred from its 'PUMS2018_counties' sheet, which the county averages
(calculations.pums_county_shares) reproduce to within about 0.1 percentage points.
"""

import numpy as np
import pandas as pd

# HUD household-size adjustment to the 4-person median, for 1 to 8 people
HOUSEHOLD_SIZE_FACTORS = [0.70, 0.80, 0.90, 1.00, 1.08, 1.16, 1.24, 1.32]
PEOPLE_PER_BEDROOM = 1.5  # household size assumed for a unit, per bedroom; 1 person for a studio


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


def puma_shares(pums, income_limits, value_to_income):
    """Shares of each PUMA's rentals, households and owner-occupied units at the higher income
    levels, for every county the PUMA covers.

    pums: PUMS housing records with county_id, PUMA, TEN, GRNTP, VALP, ADJHSG, ADJINC, BDSP, NP,
    HINCP, WGTP and units_2020 (2020 Census housing units in that part of the county). A record
    can appear once for each county its PUMA covers; it is compared to that county's limits.
    income_limits: HUD income limits by county_id, in the PUMS dollar year, with
    median_family_income (4-person) and the published 80% limits l80_1 to l80_8.
    value_to_income: home value that is affordable per dollar of income.

    - A rental is affordable at the level where 30% of income covers its gross rent.
    - A household's level compares its income to the limits for its number of people.
    - An owner unit is affordable at the level where income times value_to_income covers its value.

    Rentals and owner units use the limits for their number of bedrooms. The 80% level is HUD's
    published limit, which has caps and floors; 100% and 120% are ratios of the median, but the
    100% level for households and owner units is never below the 80% limit. Households with zero or
    negative income, 9 or more people, or 6 or more bedrooms are left out."""
    records = _hapt_households(pums)
    median_by_size, l80_by_size = _limits_by_size(income_limits)

    def weighted_shares(df, levels):
        """Weighted share of the records in df that are in each level ({name: True/False array})."""
        puma = [df['county_id'], df['PUMA']]
        weights = pd.DataFrame({name: df['WGTP'] * in_level for name, in_level in levels.items()})
        return weights.groupby(puma).sum().div(df['WGTP'].groupby(puma).sum(), axis=0)

    def limits_by_bedrooms(df):
        return (
            _limit_for_bedrooms(l80_by_size, df['county_id'], df['BDSP']),
            _limit_for_bedrooms(median_by_size, df['county_id'], df['BDSP']),
        )

    # Rentals. ADJHSG and ADJINC carry six implied decimals.
    rentals = records[(records['TEN'] == 3) & records['GRNTP'].notna()]
    ami_80, ami_100 = limits_by_bedrooms(rentals)
    income = (rentals['GRNTP'] * rentals['ADJHSG'] / 1e6 * 12 / 0.3).to_numpy()
    over_80 = income > ami_80
    rental_shares = weighted_shares(rentals, {
        'rental_80_100': over_80 & (income <= ami_100),
        'rental_100_120': over_80 & (income > ami_100) & (income <= 1.2 * ami_100),
        'rental_over_120': over_80 & (income > 1.2 * ami_100),
    })

    # Households
    rows, size = np.arange(len(records)), records['NP'].to_numpy(dtype=int) - 1
    ami_80 = l80_by_size.reindex(records['county_id']).to_numpy(dtype=float)[rows, size]
    ami_100 = median_by_size.reindex(records['county_id']).to_numpy(dtype=float)[rows, size]
    income = (records['HINCP'] * records['ADJINC'] / 1e6).to_numpy()
    over_100 = income > np.maximum(ami_100, ami_80)
    household_shares = weighted_shares(records, {
        'households_over_100': over_100,
        'households_100_120': over_100 & (income <= 1.2 * ami_100),
    })

    # Owner-occupied units
    owned = records[records['TEN'].isin([1, 2]) & records['VALP'].notna()]
    ami_80, ami_100 = limits_by_bedrooms(owned)
    income = (owned['VALP'] * owned['ADJHSG'] / 1e6 / value_to_income).to_numpy()
    over_100 = income > np.maximum(ami_100, ami_80)
    owner_shares = weighted_shares(owned, {
        'owner_over_100': over_100,
        'owner_100_120': over_100 & (income <= 1.2 * ami_100),
    })

    units = records.groupby(['county_id', 'PUMA'])['units_2020'].first()
    return pd.concat([units, rental_shares, household_shares, owner_shares], axis=1).reset_index()
