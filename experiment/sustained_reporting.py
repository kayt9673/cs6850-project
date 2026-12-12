"""Paired summaries for sustained_dynamic; rebuild without rerunning planning."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


SCENARIO = ['network', 'activity', 'activity_replicate', 'beta', 'trial']
CELL = ['network', 'activity', 'activity_replicate', 'beta', 'budget_fraction']
SEEDS = ['activity_seed', 'evaluation_seed', 'planning_seed']


def depth_group(waves):
    if waves == 0:
        return '0 waves'
    if waves == 1:
        return '1 wave'
    if waves < 4:
        return '2-3 waves'
    if waves < 10:
        return '4-9 waves'
    return '10+ waves'


def _critical95(n):
    if n < 2:
        return np.nan
    small = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571}
    if n in small:
        return small[n]
    df, z = n-1, 1.959963984540054
    return (z + (z**3+z)/(4*df) +
            (5*z**5+16*z**3+3*z)/(96*df**2) +
            (3*z**7+19*z**5+17*z**3-15*z)/(384*df**3))


def paired_outcomes(raw):
    rows = []
    keys = CELL + ['trial']
    for control in ('mig', 'ar'):
        a = raw[raw.method == 'cib']
        b = raw[raw.method == control]
        if a.empty or b.empty:
            continue
        pair = a.merge(b, on=keys, suffixes=('_cib', '_control'), validate='one_to_one')
        if (len(pair) != len(a) or len(pair) != len(b) or
                not (pair.evaluation_seed_cib == pair.evaluation_seed_control).all()):
            raise ValueError('Methods must have exactly matched evaluation scenarios')
        for column in ('activity_seed', 'untreated_infected', 'untreated_waves'):
            if not (pair[column+'_cib'] == pair[column+'_control']).all():
                raise ValueError('Methods must share activity and untreated diagnostics')
        data = pair[keys].copy()
        data['control'] = control
        data['evaluation_seed'] = pair.evaluation_seed_cib
        data['untreated_infected'] = pair.untreated_infected_cib
        data['untreated_waves'] = pair.untreated_waves_cib
        data['depth_group'] = data.untreated_waves.map(depth_group)
        data['infected_cib'] = pair.infected_cib
        data['infected_control'] = pair.infected_control
        data['delta_infected'] = pair.infected_cib-pair.infected_control
        data['delta_immunized'] = pair.immunized_cib-pair.immunized_control
        rows.append(data)
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()


def paired_summary(pairs):
    """Intervals use paired outbreaks within a fixed activity realization.

    Activity replicates and budget caps remain separate; they are never counted
    as extra independent outbreaks in these intervals.
    """
    rows = []
    if pairs.empty:
        return pd.DataFrame()
    for values, group in pairs.groupby(CELL + ['control']):
        strata = [('All', group), *group.groupby('depth_group')]
        for stratum, data in strata:
            n = len(data)
            delta = data.delta_infected
            mean = delta.mean()
            half = _critical95(n)*delta.std(ddof=1)/np.sqrt(n)
            rows.append(dict(zip(CELL + ['control'], values), depth_group=stratum,
                             paired_outbreaks=n, mean_infected_cib=data.infected_cib.mean(),
                             mean_infected_control=data.infected_control.mean(),
                             mean_delta_infected=mean, ci95_low=mean-half, ci95_high=mean+half,
                             cib_wins=int((delta < 0).sum()), ties=int((delta == 0).sum()),
                             cib_losses=int((delta > 0).sum()),
                             mean_delta_immunized=data.delta_immunized.mean()))
    return pd.DataFrame(rows)


def report(output):
    output = Path(output)
    raw = pd.read_csv(output / 'raw.csv', dtype={key: 'uint64' for key in SEEDS},
                      float_precision='round_trip')
    if raw.duplicated(CELL + ['trial', 'method']).any():
        raise ValueError('Duplicate method/scenario results')
    if (raw.infected > raw.untreated_infected).any():
        raise ValueError('Immunized outbreak exceeds its paired untreated outbreak')
    untreated = raw[SCENARIO + ['evaluation_seed', 'untreated_infected', 'untreated_waves']]
    if (untreated.groupby(SCENARIO).nunique() > 1).any().any():
        raise ValueError('Untreated scenario diagnostics are inconsistent across methods or budgets')
    untreated = untreated.drop_duplicates(SCENARIO).copy()
    untreated['depth_group'] = untreated.untreated_waves.map(depth_group)
    untreated.to_csv(output / 'untreated_scenarios.csv', index=False)
    counts = untreated.groupby(['network', 'activity', 'activity_replicate', 'beta',
                                'depth_group']).size().rename('scenarios').reset_index()
    counts.to_csv(output / 'depth_counts.csv', index=False)
    summary = raw.groupby(CELL + ['method']).agg(
        trials=('infected', 'size'), mean_infected=('infected', 'mean'),
        mean_infection_fraction=('infection_fraction', 'mean'),
        mean_immunized=('immunized', 'mean'), mean_waves=('waves', 'mean'),
        mean_seconds=('runtime_seconds', 'mean'), total_seconds=('runtime_seconds', 'sum')
    ).reset_index()
    summary.to_csv(output / 'method_summary.csv', index=False)
    pairs = paired_outcomes(raw)
    pairs.to_csv(output / 'paired_outbreaks.csv', index=False)
    comparisons = paired_summary(pairs)
    comparisons.to_csv(output / 'paired_summary.csv', index=False)
    stats = dict(evaluations=len(raw), unique_outbreaks=len(untreated),
                 recorded_compute_seconds=float(raw.runtime_seconds.sum()),
                 mean_untreated_infected=float(untreated.untreated_infected.mean()),
                 fraction_spreading=float((untreated.untreated_waves >= 1).mean()),
                 fraction_4plus_waves=float((untreated.untreated_waves >= 4).mean()),
                 fraction_10plus_waves=float((untreated.untreated_waves >= 10).mean()))
    (output / 'run_stats.json').write_text(json.dumps(stats, indent=2)+'\n')
    _plots(output, untreated, comparisons)


def _plots(output, untreated, comparisons):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    def save(fig, stem):
        fig.tight_layout()
        for suffix in ('png', 'pdf'):
            fig.savefig(output / f'{stem}.{suffix}', dpi=150)
        plt.close(fig)

    # Unique untreated scenarios, with each beta and network kept separate.
    depth_order = ['0 waves', '1 wave', '2-3 waves', '4-9 waves', '10+ waves']
    depth = pd.crosstab([untreated.network, untreated.beta], untreated.depth_group,
                        normalize='index').reindex(columns=depth_order, fill_value=0)
    ax = depth.plot.bar(stacked=True, figsize=(9, 4))
    ax.set(xlabel='Network and transmission parameter', ylabel='Fraction of untreated scenarios',
           title='Untreated outbreak depth (all trials retained)')
    ax.legend(title='Transmission waves', fontsize=8)
    save(ax.figure, 'untreated_depth')
    if comparisons.empty:
        return
    # Display each activity realization, rather than pooling its outbreaks with
    # other realizations and presenting a misleadingly narrow interval.
    data = comparisons[(comparisons.control == 'mig') & (comparisons.depth_group == 'All')]
    fig, ax = plt.subplots(figsize=(10, 5))
    for (network, activity, replicate, beta), line in data.groupby(
            ['network', 'activity', 'activity_replicate', 'beta']):
        line = line.sort_values('budget_fraction')
        ax.plot(100*line.budget_fraction, line.mean_delta_infected, marker='o',
                label=f'{network}, {activity}, r{replicate+1}, beta={beta}')
    ax.axhline(0, color='black', linewidth=.8)
    ax.set(xlabel='Budget cap (% of nodes)', ylabel='Mean infected: CIB minus MIG',
           title='Paired dynamic comparison; negative favors CIB')
    ax.legend(fontsize=6, bbox_to_anchor=(1.02, 1), loc='upper left')
    save(fig, 'cib_vs_mig')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', help='Completed sustained_dynamic run folder')
    args = parser.parse_args()
    report(args.output)
