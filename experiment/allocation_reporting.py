"""Rebuild paired crossover tables and figures from a completed allocation run."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


SCENARIO = ['network', 'activity', 'activity_replicate', 'beta', 'trial']
CELL = ['network', 'activity', 'activity_replicate', 'beta', 'budget']
SEEDS = ['activity_seed', 'evaluation_seed', 'planning_seed']
CONTRASTS = [('adaptive_cib', 'upfront_cib'), ('adaptive_mig', 'upfront_cib'),
             ('adaptive_cib', 'upfront_ar'), ('adaptive_mig', 'upfront_ar'),
             ('adaptive_cib', 'adaptive_mig'), ('delayed_cib', 'upfront_cib'),
             ('adaptive_cib', 'delayed_cib')]


def depth_group(waves):
    return ('0' if waves == 0 else '1' if waves == 1 else '2-3' if waves < 4
            else '4-9' if waves < 10 else '10+')


def critical95(n):
    if n < 2:
        return np.nan
    small = {2: 12.706, 3: 4.303, 4: 3.182, 5: 2.776, 6: 2.571}
    if n in small:
        return small[n]
    df, z = n-1, 1.959963984540054
    return (z+(z**3+z)/(4*df)+(5*z**5+16*z**3+3*z)/(96*df**2)
            +(3*z**7+19*z**5+17*z**3-15*z)/(384*df**3))


def paired_outcomes(raw):
    rows = []
    for treatment, control in CONTRASTS:
        a, b = raw[raw.method == treatment], raw[raw.method == control]
        if a.empty or b.empty:
            continue
        pair = a.merge(b, on=CELL+['trial'], suffixes=('_a', '_b'), validate='one_to_one')
        if len(pair) != len(a) or len(pair) != len(b):
            raise ValueError('Methods have unmatched scenarios')
        for field in ('evaluation_seed', 'activity_seed', 'initial_seed', 'untreated_infected',
                      'untreated_waves', 'containment_feasible', 'nodes'):
            if not (pair[field+'_a'] == pair[field+'_b']).all():
                raise ValueError(f'Paired methods disagree on {field}')
        data = pair[CELL+['trial']].copy()
        data['treatment'], data['control'] = treatment, control
        for column in ('evaluation_seed', 'initial_seed', 'untreated_infected',
                       'untreated_waves', 'containment_feasible'):
            data[column] = pair[column+'_a']
        data['depth_group'] = data.untreated_waves.map(depth_group)
        data['infected_treatment'], data['infected_control'] = pair.infected_a, pair.infected_b
        data['delta_infected'] = pair.infected_a-pair.infected_b
        data['delta_pp'] = 100*data.delta_infected/pair.nodes_a
        data['delta_immunized'] = pair.immunized_a-pair.immunized_b
        if treatment == 'adaptive_cib' and control == 'upfront_cib':
            one = pair.budget == 1
            if not (pair.loc[one, 'protected_nodes_a'] == pair.loc[one, 'protected_nodes_b']).all():
                raise ValueError('B=1 CIB choices differ')
            if not (data.loc[one, 'delta_infected'] == 0).all():
                raise ValueError('B=1 CIB outcomes differ')
        rows.append(data)
    if not rows:
        raise ValueError('No paired contrasts available')
    return pd.concat(rows, ignore_index=True)


def paired_summary(pairs):
    rows = []
    groups = CELL+['treatment', 'control']
    for values, data in pairs.groupby(groups):
        subsets = [('All', data)] + [('depth '+k, g) for k, g in data.groupby('depth_group')]
        for label, group in subsets:
            n = len(group)
            mean = group.delta_pp.mean()
            half = critical95(n)*group.delta_pp.std(ddof=1)/np.sqrt(n)
            rows.append(dict(zip(groups, values), subgroup=label, paired_outbreaks=n,
                mean_infected_treatment=group.infected_treatment.mean(),
                mean_infected_control=group.infected_control.mean(),
                mean_delta_pp=mean, ci95_low_pp=mean-half, ci95_high_pp=mean+half,
                wins=int((group.delta_pp < 0).sum()), ties=int((group.delta_pp == 0).sum()),
                losses=int((group.delta_pp > 0).sum()),
                mean_delta_immunized=group.delta_immunized.mean()))
    return pd.DataFrame(rows)


def report(output):
    from .adaptive_upfront import evaluation_count
    output = Path(output)
    manifest = json.loads((output/'manifest.json').read_text())
    if manifest.get('experiment') != 'adaptive_upfront_v1':
        raise ValueError('Expected an adaptive_upfront run')
    c = manifest['config']
    raw = pd.read_csv(output/'raw.csv', dtype={**{k: 'uint64' for k in SEEDS}, 'initial_seed': str},
                      float_precision='round_trip')
    if len(raw) != evaluation_count(c) or raw.evaluation_index.tolist() != list(range(1, len(raw)+1)):
        raise ValueError('Run is incomplete or evaluation indices are invalid; resume it first')
    if raw.duplicated(CELL+['trial', 'method']).any():
        raise ValueError('Duplicate policy evaluation')
    if not (raw.groupby(CELL+['method']).size() == c['trials']).all():
        raise ValueError('Incomplete parameter setting')
    if set(raw.method) != set(c['methods']):
        raise ValueError('Unexpected methods')
    if ((raw.infected < 1) | (raw.infected > raw.untreated_infected) |
            (raw.immunized > raw.budget) | (raw.immunized < 0)).any():
        raise ValueError('Invalid infection or immunization count')
    for row in raw.itertuples():
        protected = json.loads(row.protected_nodes)
        if row.initial_seed in protected or len(set(protected)) != row.immunized:
            raise ValueError('Invalid protected node list')
    feasible = raw.containment_feasible == 1
    if not (raw.loc[feasible, 'containment_infected'] == 1).all():
        raise ValueError('Neighborhood containment check failed')
    fields = ['evaluation_seed', 'activity_seed', 'initial_seed', 'seed_degree',
              'untreated_infected', 'untreated_waves']
    if (raw.groupby(SCENARIO)[fields].nunique() != 1).any().any():
        raise ValueError('Shared scenario diagnostics differ across policies or budgets')
    untreated = raw[SCENARIO+fields].drop_duplicates(SCENARIO).copy()
    untreated['depth_group'] = untreated.untreated_waves.map(depth_group)
    untreated.to_csv(output/'untreated_scenarios.csv', index=False)
    summary = raw.groupby(CELL+['method']).agg(
        trials=('infected', 'size'), mean_infected=('infected', 'mean'),
        mean_infected_percent=('infection_fraction', lambda x: 100*x.mean()),
        mean_immunized=('immunized', 'mean'), mean_utilization=('utilization', 'mean'),
        mean_standalone_seconds=('runtime_seconds', 'mean'),
        compute_seconds=('compute_seconds', 'sum')).reset_index()
    summary.to_csv(output/'method_summary.csv', index=False)
    pairs = paired_outcomes(raw)
    pairs.to_csv(output/'paired_outbreaks.csv', index=False)
    comparisons = paired_summary(pairs)
    comparisons.to_csv(output/'paired_summary.csv', index=False)
    primary = comparisons[(comparisons.treatment == 'adaptive_cib') &
                          (comparisons.control == 'upfront_cib') & (comparisons.subgroup == 'All')].copy()
    primary['direction'] = np.where(primary.mean_delta_pp < 0, 'adaptive',
                                   np.where(primary.mean_delta_pp > 0, 'upfront', 'tie'))
    primary['interval_excludes_zero'] = (primary.ci95_high_pp < 0) | (primary.ci95_low_pp > 0)
    primary.to_csv(output/'crossover_by_realization.csv', index=False)
    # Equal weighting is valid for this balanced grid; no pooled interval is
    # claimed across the nine heterogeneous activity realizations.
    pooled = primary.groupby(['network', 'beta', 'budget']).agg(
        mean_delta_pp=('mean_delta_pp', 'mean'), realizations=('mean_delta_pp', 'size'),
        min_realization_delta_pp=('mean_delta_pp', 'min'),
        max_realization_delta_pp=('mean_delta_pp', 'max')).reset_index()
    pooled.to_csv(output/'crossover_descriptive.csv', index=False)
    checks = raw[feasible].groupby(CELL+['method']).agg(
        eligible_trials=('infected', 'size'), mean_infected=('infected', 'mean'),
        failed_to_contain=('infected', lambda x: int((x > 1).sum()))).reset_index()
    checks.to_csv(output/'containment_checks.csv', index=False)
    stats = dict(evaluations=len(raw), unique_outbreaks=len(untreated),
                 recorded_compute_seconds=float(raw.compute_seconds.sum()),
                 mean_untreated_infected=float(untreated.untreated_infected.mean()),
                 fraction_spreading=float((untreated.untreated_waves >= 1).mean()),
                 fraction_4plus_waves=float((untreated.untreated_waves >= 4).mean()),
                 fraction_10plus_waves=float((untreated.untreated_waves >= 10).mean()),
                 b1_identity_checked=bool(1 in c['budgets']))
    (output/'run_stats.json').write_text(json.dumps(stats, indent=2)+'\n')
    _plots(output, primary, pooled, summary)


def _plots(output, primary, pooled, summary):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    def save(fig, stem):
        fig.tight_layout()
        for suffix in ('png', 'pdf'):
            fig.savefig(output/f'{stem}.{suffix}', dpi=150, bbox_inches='tight')
        plt.close(fig)

    def heatmap(ax, frame, limit, title):
        table = frame.pivot(index='beta', columns='budget', values='mean_delta_pp').sort_index()
        mesh = ax.imshow(table, cmap='RdBu_r', vmin=-limit, vmax=limit, aspect='auto')
        ax.set(xticks=range(len(table.columns)), xticklabels=table.columns,
               yticks=range(len(table.index)), yticklabels=table.index,
               xlabel='Budget (nodes)', ylabel='Beta', title=title)
        for i in range(len(table.index)):
            for j in range(len(table.columns)):
                v = table.iloc[i, j]
                ax.text(j, i, f'{v:.2f}', ha='center', va='center', fontsize=8,
                        color='white' if abs(v) > .6*limit else 'black')
        return mesh

    for number, network in enumerate(primary.network.unique()):
        data = primary[primary.network == network]
        limit = max(float(data.mean_delta_pp.abs().max()), .01)
        groups = list(data.groupby(['activity', 'activity_replicate']))
        columns = min(3, len(groups))
        rows = (len(groups)+columns-1)//columns
        fig, axes = plt.subplots(rows, columns, figsize=(5*columns, 3.6*rows), squeeze=False)
        for ax, ((activity, replicate), frame) in zip(axes.flat, groups):
            heatmap(ax, frame, limit, f'{activity}, realization {replicate+1}')
        for ax in list(axes.flat)[len(groups):]:
            ax.set_visible(False)
        fig.suptitle(f'{network}: adaptive CIB minus immediate CIB\n'
                     'Percentage points; blue favors adaptive, red favors immediate.\n'
                     'Conditional intervals: paired_summary.csv', fontsize=10)
        save(fig, f'crossover-realizations-{number}')
        fig, ax = plt.subplots(figsize=(7, 4.5))
        frame = pooled[pooled.network == network]
        heatmap(ax, frame, max(float(frame.mean_delta_pp.abs().max()), .01),
                f'{network}: mean paired difference (percentage points)\nEqual-weight descriptive average; no pooled inference')
        save(fig, f'crossover-descriptive-{number}')
        fig, axes = plt.subplots(1, len(data.beta.unique()), figsize=(5*len(data.beta.unique()), 4), squeeze=False)
        for ax, beta in zip(axes.flat, sorted(data.beta.unique())):
            curves = summary[(summary.network == network) & (summary.beta == beta)]
            for method, line in curves.groupby('method'):
                curve = line.groupby('budget').mean_infected_percent.mean()
                ax.plot(curve.index, curve.values, marker='o', label=method)
            ax.set(xlabel='Budget (nodes)', ylabel='Final infected (%)', title=f'{network}, beta={beta}')
            ax.legend(fontsize=7)
        save(fig, f'infection-budget-{number}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', help='Completed adaptive_upfront output folder')
    report(parser.parse_args().output)
