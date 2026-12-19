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

    Returns production, vacated units, and a list with the (built, vacated, remaining) arrays of
    each step. The last item is the final adjustment described below.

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
    history = [(built, vacated, remaining)]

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
        history.append((built, vacated, remaining))

    # Leftover 0-30% need is built; its vacated units reduce production at the higher levels
    leftover_vacated = remaining[0] * shares[0]
    leftover_built = np.array([remaining[0], 0, 0, 0, 0])
    production = np.maximum(total_built + leftover_built - leftover_vacated, 0)
    history.append((production - total_built, leftover_vacated, np.zeros(5)))
    return production, total_vacated + leftover_vacated, history
