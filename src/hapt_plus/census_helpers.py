import numpy as np
import pandas as pd
import requests

# Geography columns the Census API appends to every response.
GEOGRAPHY_COLUMNS = [
    'state', 'county', 'tract', 'block group', 'block', 'place',
    'congressional district',
]

# ACS annotation values returned in place of a number. See
# https://www.census.gov/data/developers/data-sets/acs-1year/notes-on-acs-estimate-and-annotation-values.html
ACS_ANNOTATION_VALUES = [
    -999999999, -888888888, -666666666, -555555555, -333333333, -222222222,
]


class CensusApi:
    def __init__(self, api_key, timeout=15):
        self.api_key = api_key
        self.timeout = timeout

    def get_table(self, variables, year, for_predicates, in_predicates, dataset_url):
        """
        Takes in a list of variables and returns a dataframe
        """
        HOST = "https://api.census.gov/data"
        base_url = "/".join([HOST, str(year), dataset_url])
        chunks = [variables[x:x+45] for x in range(0, len(variables), 45)]
        df = pd.DataFrame()
        for chunk in chunks:
            predicates = {}
            predicates["get"] = ",".join(chunk)
            predicates["for"] = for_predicates
            if in_predicates is not None:
                predicates["in"] = in_predicates
            predicates["key"] = self.api_key
            r = requests.get(base_url, params=predicates, timeout=self.timeout)
            try:
                data = r.json()
            except ValueError:
                raise RuntimeError(
                    f"Census API returned a non-JSON response (HTTP {r.status_code}). "
                    "Check that the API key is valid."
                ) from None
            chunk_df = pd.DataFrame(data[1:], columns=data[0])
            if df.empty:
                df = chunk_df
            else:
                df.drop(columns=GEOGRAPHY_COLUMNS, inplace=True, errors='ignore')
                df = df.merge(chunk_df, left_index=True, right_index=True)
        return df

    @staticmethod
    def combine_groups(variables_dict, df):
        """
        Takes in a dictionary of variables and a dataframe and sums any variables that 
        are made up of multiple census columns.
        """
        for key, value in variables_dict.items():
            df[key] = df[value].astype(float).sum(axis=1)
            df = df.drop(value, axis=1)
        return df

    @staticmethod
    def create_in_predicates(geog, county_ids, state_id):
        """
        Takes in a geography and returns in_predicates
        """
        county_ids_str = [str(county_id)[2:] for county_id in county_ids]
        if geog in ['tract', 'block group', 'block']:
            counties_str = ','.join(county_ids_str)
            in_predicates = f'state:{str(state_id)}', f'county:{counties_str}'
        elif geog in ['county', 'place', 'congressional district']:
            in_predicates = f'state:{str(state_id)}'
        elif geog == 'state':
            in_predicates = None
        else:
            raise ValueError("geog must be: 'state', 'county', 'congressional district', 'place', 'tract', 'block group' or 'block'")
        return in_predicates

    def get_dec_data(self, variables_dict, year, geog, dataset, county_ids, state_id):
        """
        Takes in a dictionary of variables and returns decennial data in a dataframe.
        """
        in_predicates = self.create_in_predicates(geog, county_ids, state_id)
        for_predicates = f'{geog}:*'
        dataset_url = f'dec/{dataset}'
        start_vars = ['GEO_ID', 'NAME']
        variables = [i for j in variables_dict.values() for i in j]
        variables = start_vars + variables
        df = self.get_table(variables, year, for_predicates, in_predicates, dataset_url)
        df = self.combine_groups(variables_dict, df)
        df = self.create_geoid(geog, df)
        df.rename(columns={'NAME': 'name'}, inplace=True)
        df = df[['geoid', 'name'] + list(variables_dict.keys())]
        return df

    def get_acs_data(self, variables_dict, year, geog, county_ids, state_id, dataset='acs5'):
        """
        Takes in a dictionary of ACS estimate variables and returns ACS data in a dataframe.

        variables_dict maps output column names to lists of estimate variables, e.g.
        {'renter_hh': ['B25003_003E']}. Variables listed together are summed.

        dataset is the path under acs/, e.g. 'acs5', 'acs1', 'acs5/subject' or
        'acs5/profile'.

        ACS annotation values (e.g. -666666666) become NaN.
        """
        if geog == 'block':
            raise ValueError("ACS data is not published at the block level")
        # dict.fromkeys de-duplicates while keeping order, so a variable can appear in
        # more than one group but is only requested once.
        acs_vars = list(dict.fromkeys(i for j in variables_dict.values() for i in j))

        in_predicates = self.create_in_predicates(geog, county_ids, state_id)
        # At state level there is no 'in' clause, so filter to state_id in 'for'.
        for_predicates = f'state:{state_id}' if geog == 'state' else f'{geog}:*'
        dataset_url = f'acs/{dataset}'
        variables = ['GEO_ID', 'NAME'] + acs_vars
        df = self.get_table(variables, year, for_predicates, in_predicates, dataset_url)

        df[acs_vars] = df[acs_vars].astype(float).replace(ACS_ANNOTATION_VALUES, np.nan)
        for key, value in variables_dict.items():
            # min_count keeps the result NaN if any component is missing, rather than
            # silently summing to a partial total.
            df[key] = df[value].sum(axis=1, min_count=len(value))

        df = self.create_geoid(geog, df)
        df.rename(columns={'NAME': 'name'}, inplace=True)
        return df[['geoid', 'name'] + list(variables_dict.keys())]

    def get_dec_county_totals(self, state_id, year=2020):
        """
        Returns total population, group quarters population, total housing units and
        occupied housing units for every county in a state from the decennial census.
        """
        if year not in COUNTY_TOTALS_YEAR_CONFIG:
            raise ValueError(
                f"No county totals configured for {year}. "
                f"Supported years: {sorted(COUNTY_TOTALS_YEAR_CONFIG)}"
            )
        dataset, variables_dict = COUNTY_TOTALS_YEAR_CONFIG[year]
        # County geography only needs the state predicate, so no county ids are required.
        df = self.get_dec_data(variables_dict, year, 'county', dataset, [], state_id)
        return df.rename(columns={'geoid': 'county_id'})

    def get_dec_headship_rates(self, state_id, year=2000):
        """
        Returns the state's headship rates (householders / population in households) by age
        group from the decennial census, as a series indexed by age group.
        """
        if year not in HEADSHIP_YEAR_CONFIG:
            raise ValueError(
                f"No headship rate tables configured for {year}. "
                f"Supported years: {sorted(HEADSHIP_YEAR_CONFIG)}"
            )
        totals = {}
        for measure, (dataset, variables_dict) in HEADSHIP_YEAR_CONFIG[year].items():
            df = self.get_dec_data(variables_dict, year, 'state', dataset, [], state_id)
            totals[measure] = df.set_index('geoid').loc[state_id, list(variables_dict)].astype(float)
        return (totals['hh'] / totals['hh_pop']).rename_axis('age_group')

    def get_acs_age_data(self, state_id, year=2020, geog='state', county_ids=()):
        """
        Returns ACS 5-year total population, householders and group quarters population
        by age as a long dataframe with columns geoid, name, measure, age_group, estimate.

        measure is 'pop', 'hh' or 'gq_pop'. Bins for 'pop' and 'hh' align (the
        householder bins from B25007, plus age_0_14 for 'pop'). 'gq_pop' uses the same
        bins except 55-64, which B26101 does not split.
        Each measure also has an age_group 'total' straight from the table's total.
        """
        if year not in ACS_AGE_YEAR_CONFIG:
            raise ValueError(
                f"No ACS age data configured for {year}. "
                f"Supported years: {sorted(ACS_AGE_YEAR_CONFIG)}"
            )
        frames = []
        for measure, (dataset, variables_dict) in ACS_AGE_YEAR_CONFIG[year].items():
            df = self.get_acs_data(variables_dict, year, geog, county_ids, state_id, dataset)
            df = df.melt(id_vars=['geoid', 'name'], var_name='age_group', value_name='estimate')
            df.insert(2, 'measure', measure)
            frames.append(df)
        return pd.concat(frames, ignore_index=True)

    def create_geoid(self, geog, df):
        geog_slices = {
            'block': -15,
            'tract': -11,
            'block group': -12,
            'county': -5,
            'place': -7,
            'congressional district': -4,
            'state': -2
        }
        df['geoid'] = df['GEO_ID'].str.slice(start=geog_slices[geog]).astype('int64')
        return df


# ---------------------------------------------------------------------------
# Decennial census variable specifications
# ---------------------------------------------------------------------------

# 2000 SF1 P021 (householders by age) and SF4 PCT005 (population in households by age), used for
# the 2000 headship rates. The ACS did not exist in 2000.
HEADSHIP_YEAR_CONFIG = {
    2000: {
        'hh': ('sf1', {
            'age_15_24': ['P021003', 'P021012'],
            'age_25_34': ['P021004', 'P021013'],
            'age_35_44': ['P021005', 'P021014'],
            'age_45_54': ['P021006', 'P021015'],
            'age_55_64': ['P021007', 'P021016'],
            'age_65_74': ['P021008', 'P021017'],
            'age_75_84': ['P021009', 'P021018'],
            'age_85_plus': ['P021010', 'P021019'],
        }),
        'hh_pop': ('sf4', {
            'age_15_24': [
                'PCT005006', 'PCT005007', 'PCT005008', 'PCT005009', 'PCT005010',
                'PCT005030', 'PCT005031', 'PCT005032', 'PCT005033', 'PCT005034',
            ],
            'age_25_34': ['PCT005011', 'PCT005012', 'PCT005035', 'PCT005036'],
            'age_35_44': ['PCT005013', 'PCT005014', 'PCT005037', 'PCT005038'],
            'age_45_54': ['PCT005015', 'PCT005016', 'PCT005039', 'PCT005040'],
            'age_55_64': [
                'PCT005017', 'PCT005018', 'PCT005019',
                'PCT005041', 'PCT005042', 'PCT005043',
            ],
            'age_65_74': [
                'PCT005020', 'PCT005021', 'PCT005022',
                'PCT005044', 'PCT005045', 'PCT005046',
            ],
            'age_75_84': ['PCT005023', 'PCT005024', 'PCT005047', 'PCT005048'],
            'age_85_plus': ['PCT005025', 'PCT005049'],
        }),
    },
}

# 2020 DHC P1 (total population), P18 (group quarters population),
# H1 (housing units) and H3 (occupancy status), used for county totals.
COUNTY_TOTALS_YEAR_CONFIG = {
    2020: ('dhc', {
        'total_pop': ['P1_001N'],
        'gq_pop': ['P18_001N'],
        'total_units': ['H1_001N'],
        'occupied_units': ['H3_002N'],
        'gq_other_inst': ['PCO10_001N']
    }),
}

# ---------------------------------------------------------------------------
# ACS variable specifications
# ---------------------------------------------------------------------------

# ACS 5-year B01001: SEX BY AGE (total population). Collapsed to match the
# householder bins in B25007, with under-15 kept as its own bin.
ACS_POP_DICT_B01001 = {
    'total': ['B01001_001E'],
    'age_0_14': [
        'B01001_003E', 'B01001_004E', 'B01001_005E',
        'B01001_027E', 'B01001_028E', 'B01001_029E',
    ],
    'age_15_24': [
        'B01001_006E', 'B01001_007E', 'B01001_008E', 'B01001_009E', 'B01001_010E',
        'B01001_030E', 'B01001_031E', 'B01001_032E', 'B01001_033E', 'B01001_034E',
    ],
    'age_25_34': ['B01001_011E', 'B01001_012E', 'B01001_035E', 'B01001_036E'],
    'age_35_44': ['B01001_013E', 'B01001_014E', 'B01001_037E', 'B01001_038E'],
    'age_45_54': ['B01001_015E', 'B01001_016E', 'B01001_039E', 'B01001_040E'],
    'age_55_59': ['B01001_017E', 'B01001_041E'],
    'age_60_64': ['B01001_018E', 'B01001_019E', 'B01001_042E', 'B01001_043E'],
    'age_65_74': [
        'B01001_020E', 'B01001_021E', 'B01001_022E',
        'B01001_044E', 'B01001_045E', 'B01001_046E',
    ],
    'age_75_84': ['B01001_023E', 'B01001_024E', 'B01001_047E', 'B01001_048E'],
    'age_85_plus': ['B01001_025E', 'B01001_049E'],
}

# ACS 5-year B25007: TENURE BY AGE OF HOUSEHOLDER (owner + renter). This is the
# most detailed householder-age table in the ACS.
ACS_HH_DICT_B25007 = {
    'total': ['B25007_001E'],
    'age_15_24': ['B25007_003E', 'B25007_013E'],
    'age_25_34': ['B25007_004E', 'B25007_014E'],
    'age_35_44': ['B25007_005E', 'B25007_015E'],
    'age_45_54': ['B25007_006E', 'B25007_016E'],
    'age_55_59': ['B25007_007E', 'B25007_017E'],
    'age_60_64': ['B25007_008E', 'B25007_018E'],
    'age_65_74': ['B25007_009E', 'B25007_019E'],
    'age_75_84': ['B25007_010E', 'B25007_020E'],
    'age_85_plus': ['B25007_011E', 'B25007_021E'],
}

# ACS 5-year B26101: GROUP QUARTERS TYPE (3 TYPES) BY SEX BY AGE, the
# "Group quarters population" rows (both sexes). 15-17 and 18-24 are combined so
# the bins nest inside the 5-year GMA forecast bins; 55-64 cannot be split.
ACS_GQ_POP_DICT_B26101 = {
    'total': ['B26101_034E'],
    'age_0_14': ['B26101_035E'],
    'age_15_24': ['B26101_036E', 'B26101_037E'],
    'age_25_34': ['B26101_038E'],
    'age_35_44': ['B26101_039E'],
    'age_45_54': ['B26101_040E'],
    'age_55_64': ['B26101_041E'],
    'age_65_74': ['B26101_042E'],
    'age_75_84': ['B26101_043E'],
    'age_85_plus': ['B26101_044E'],
}

ACS_AGE_TABLES = {
    'pop': ('acs5', ACS_POP_DICT_B01001),
    'hh': ('acs5', ACS_HH_DICT_B25007),
    'gq_pop': ('acs5', ACS_GQ_POP_DICT_B26101),
}
ACS_AGE_YEAR_CONFIG = {2020: ACS_AGE_TABLES, 2024: ACS_AGE_TABLES}  # the tables are the same in both years
