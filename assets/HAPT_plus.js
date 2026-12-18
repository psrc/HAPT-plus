// County projections for the HAPT+: fills in Tables 1 and 2 from the user's selections.
// HAPT_plus.ipynb puts the data on the page (#hap-data) from the tables in data/dashboard.
// Follows the NetNeedSummary and County Projection Input Data sheets of Commerce's HAPT.
(function () {
  const data = JSON.parse(document.getElementById('hap-data').textContent);
  const el = id => document.getElementById(id);
  const sum = values => values.reduce((a, b) => a + b, 0);
  const fmt = x => Math.round(x).toLocaleString('en-US');

  // Round like Excel: halves round away from zero
  const round = x => Math.sign(x) * Math.floor(Number(Math.abs(x).toFixed(9)) + 0.5);

  // Total net new housing units needed for a population target
  function netNewUnits(county, year, target) {
    const households = target * (1 - county.gq_share) / county.years[year].household_size;
    const growth = households - county.households_2020;
    const supplyGap = households / (1 - county.vacancy_rate) - county.supply_2020;
    // If the 2020 supply already exceeds the total needed but households grow, the need is the
    // household growth plus vacant units
    if (growth > 0 && supplyGap < 0) return growth / (1 - county.vacancy_rate);
    return Math.max(supplyGap, 0);
  }

  // Net new PSH units or emergency housing beds (measure: 'psh' or 'eh'), interpolated linearly
  // between the two GMA series on either side of the population target
  function interpolateNeed(yearData, measure, target) {
    const pop = yearData.population;
    const [lower, upper] = target <= pop.medium ? ['low', 'medium'] : ['medium', 'high'];
    const weight = (target - pop[lower]) / (pop[upper] - pop[lower]);
    const need = yearData[measure];
    return round(need[lower] + (need[upper] - need[lower]) * weight);
  }

  // Countywide housing needs (Table 2). Income levels are in the order of data.income_levels.
  // Each row is {total, levels: [Non-PSH, PSH, >30-50%, ..., >120%], eh}.
  function countywideNeed(county, year, target) {
    // Housing to eliminate renter cost burden and homelessness, then the rest of the net new
    // units split by the share of households at each income level
    const baseline = county.cost_burden_need.map(
      (need, i) => need + round(county.homeless_households * data.homeless_split[i])
    );
    const remaining = Math.max(netNewUnits(county, year, target) - sum(baseline), 0);
    const need = baseline.map((n, i) => n + round(county.household_share[i] * remaining));

    // PSH is part of the 0-30% need, so it can't be larger
    const pshUncapped = interpolateNeed(county.years[year], 'psh', target);
    const psh = Math.min(pshUncapped, need[0]);
    const net = [need[0] - psh, psh, ...need.slice(1)];

    const units = county.supply_share.map(share => share * county.supply_2020);
    const supply = [round(units[0] - county.psh_existing), county.psh_existing, ...units.slice(1).map(round)];

    const eh = interpolateNeed(county.years[year], 'eh', target);
    const total = net.map((n, i) => n + supply[i]);
    return {
      total: {total: sum(total), levels: total, eh: eh + county.eh_existing},
      supply: {total: county.supply_2020, levels: supply, eh: county.eh_existing},
      net: {total: sum(net), levels: net, eh: eh},
      pshUncapped: pshUncapped,
    };
  }

  const TABLE = '<div class="table-responsive"><table class="table table-sm table-striped hap-table">';
  const cells = values => values.map(v => `<td>${fmt(v)}</td>`).join('');

  function table1(name, year, population) {
    const series = Object.keys(data.series_labels).filter(s => s in population);
    return `<h3>Table 1: OFM GMA Population Projections, ${year}</h3>${TABLE}
      <thead>
        <tr><td></td><th colspan="${series.length}" scope="colgroup">${name} County Projected Population, ${year}</th></tr>
        <tr><td></td>${series.map(s => `<th scope="col">${data.series_labels[s]}</th>`).join('')}</tr>
      </thead>
      <tbody><tr><th scope="row">Projected Population (${year})</th>${cells(series.map(s => population[s]))}</tr></tbody>
      </table></div>`;
  }

  function table2(name, county, year, target) {
    const base = data.base_year;
    const need = countywideNeed(county, year, target);
    const psh = need.net.levels[1];
    const notes = [
      `* ${base} supply excludes homes in recreational use. Supply of PSH in ${base} is beds. However, projections of Net New Housing Needed (${base}-${year}) are in housing units.`,
      `** Total Future Housing Needed (${year}) excludes ${base} homes in recreational use.`,
    ];
    if (need.pshUncapped > psh) {
      notes.push(`*** The County's total projected net PSH need is ${fmt(need.pshUncapped)} units, which exceeds the ${year} projected net housing need for the 0-30% income group. The HAPT+ caps the PSH net need at ${fmt(psh)} to maintain consistency with total projected housing needs, but additional measures will be necessary at the local level to ensure the full PSH need is met.`);
    } else if (need.pshUncapped === 0) {
      notes.push('*** Insufficient data on existing populations eligible for permanent supportive housing is available to accurately project future PSH need in this county. Because members of these populations are almost certainly present in the community, some future need for PSH is anticipated, though zero net need is reported in the model.');
    }
    const row = (label, r) => `<tr><th scope="row">${label}</th>${cells([r.total, ...r.levels, r.eh])}</tr>`;
    return `<h3>Table 2: Projected Countywide Housing Needs Based on User Inputs</h3>
      <p>${name} County, Population Target = ${fmt(target)}</p>${TABLE}
      <thead>
        <tr><td rowspan="3"></td><th rowspan="3" scope="col">Total</th>
          <th colspan="7" scope="colgroup">Affordability Level (% of Area Median Income)</th>
          <th rowspan="3" scope="col">Emergency Housing/<wbr>Shelter Beds</th></tr>
        <tr><th colspan="2" scope="colgroup">0-30%</th>
          ${['30-50%', '50-80%', '80-100%', '100-120%', '120%+'].map(l => `<th rowspan="2" scope="col">${l}</th>`).join('')}</tr>
        <tr><th scope="col">Non-PSH</th><th scope="col">PSH${notes.length > 2 ? '***' : ''}</th></tr>
      </thead>
      <tbody>
        ${row(`Total Future Housing Needed (${year})**`, need.total)}
        ${row(`Estimated Housing Supply (${base})*`, need.supply)}
        ${row(`Net New Housing Needed (${base}-${year})`, need.net)}
      </tbody></table></div>
      ${notes.map(n => `<p class="hap-note">${n}</p>`).join('')}`;
  }

  function update() {
    const name = el('hap-county').value;
    const year = el('hap-year').value;
    const target = Number(el('hap-target').value);
    const county = data.counties[name];
    const population = county && year ? county.years[year].population : null;

    let message = '';
    if (target) {
      if (!county) message = 'Please select a county before Step 3.';
      else if (!year) message = 'Select a projection year in Step 2 before entering a population target.';
      else if (target < population.low || target > population.high) {
        message = 'Enter a value between the OFM Low and High projections from Table 1.';
      }
    }
    el('hap-message').textContent = message;
    el('hap-target').classList.toggle('is-invalid', message !== '');
    el('hap-table-1').innerHTML = population ? table1(name, year, population) : '';
    el('hap-table-2').innerHTML = population && target && !message ? table2(name, county, year, target) : '';
  }

  const addOptions = (id, values) => values.forEach(v => el(id).add(new Option(v, v)));
  addOptions('hap-county', Object.keys(data.counties));
  addOptions('hap-year', data.years);
  ['hap-county', 'hap-year', 'hap-target'].forEach(id => el(id).addEventListener('change', update));
  update();
})();
