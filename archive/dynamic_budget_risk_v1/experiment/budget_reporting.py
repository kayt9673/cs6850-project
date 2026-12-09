"""Paired budget-allocation summaries; no simulation required to regenerate."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .budget_policy import variants
from .sustained_reporting import _critical95, depth_group


SCENARIO = ['network', 'activity', 'activity_replicate', 'activity_floor', 'beta', 'trial']
CELL = [c for c in SCENARIO if c != 'trial'] + ['budget']
SEEDS = ['activity_seed', 'evaluation_seed', 'planning_seed']


def contrasts(config):
    policies = variants(config)
    result = []
    for ranking in config['rankings']:
        result.append((f'{ranking}_upfront', f'{ranking}_one'))
        for target in config['risk_targets']:
            name = f'{ranking}_adaptive_{target:g}'
            result.extend([(name, f'{ranking}_one'), (name, f'{ranking}_upfront')])
    if set(config['rankings']) == {'cib', 'mig'}:
        for ranking, allocation, target, label in policies:
            if ranking == 'cib':
                result.append((label, label.replace('cib_', 'mig_', 1)))
    return result


def paired_outcomes(raw, config):
    tables = []
    for treatment, control in contrasts(config):
        a = raw[raw.strategy == treatment]
        b = raw[raw.strategy == control]
        pair = a.merge(b, on=CELL+['trial'], suffixes=('_a', '_b'), validate='one_to_one')
        if len(pair) != len(a) or len(pair) != len(b) or pair.empty:
            raise ValueError('Incomplete paired comparison')
        for column in ('evaluation_seed', 'activity_seed', 'untreated_waves', 'untreated_infected'):
            if not (pair[column+'_a'] == pair[column+'_b']).all():
                raise ValueError('Paired comparison does not share the same scenario')
        table = pair[CELL+['trial']].copy()
        table['treatment'], table['control'] = treatment, control
        table['evaluation_seed'] = pair.evaluation_seed_a
        table['untreated_waves'] = pair.untreated_waves_a
        table['depth_group'] = table.untreated_waves.map(depth_group)
        for column in ('infected', 'immunized', 'initial_spend'):
            table[column+'_treatment'] = pair[column+'_a']
            table[column+'_control'] = pair[column+'_b']
            table['delta_'+column] = pair[column+'_a']-pair[column+'_b']
        tables.append(table)
    return pd.concat(tables, ignore_index=True)


def paired_summary(pairs):
    rows = []
    groups = CELL+['treatment', 'control']
    for values, data in pairs.groupby(groups):
        for stratum, frame in [('All', data), *data.groupby('depth_group')]:
            delta, n = frame.delta_infected, len(frame)
            half = _critical95(n)*delta.std(ddof=1)/np.sqrt(n)
            rows.append(dict(zip(groups, values), depth_group=stratum, paired_outbreaks=n,
                mean_infected_treatment=frame.infected_treatment.mean(),
                mean_infected_control=frame.infected_control.mean(),
                mean_delta_infected=delta.mean(), ci95_low=delta.mean()-half,
                ci95_high=delta.mean()+half, wins=int((delta<0).sum()),
                ties=int((delta==0).sum()), losses=int((delta>0).sum()),
                mean_delta_immunized=frame.delta_immunized.mean(),
                mean_delta_initial_spend=frame.delta_initial_spend.mean()))
    return pd.DataFrame(rows)


def report(output):
    from .budget_experiment import evaluation_count
    output = Path(output)
    config = json.loads((output/'manifest.json').read_text())['config']
    raw = pd.read_csv(output/'raw.csv', dtype={key:'uint64' for key in SEEDS},
                      float_precision='round_trip')
    if len(raw) != evaluation_count(config) or raw.evaluation_index.tolist() != list(range(1, len(raw)+1)):
        raise ValueError('Cannot report an incomplete run or invalid evaluation sequence')
    if raw.duplicated(CELL+['trial', 'strategy']).any():
        raise ValueError('Duplicate policy evaluation')
    if (raw.infected > raw.untreated_infected).any() or (raw.infected < config['seed_count']).any():
        raise ValueError('Infection outcomes violate the paired untreated/initial bounds')
    if ((raw.immunized > raw.budget) | (raw.initial_spend > raw.immunized)).any():
        raise ValueError('Budget accounting is inconsistent')
    columns = SCENARIO+['evaluation_seed', 'untreated_infected', 'untreated_waves', 'seed_neighbors']
    untreated = raw[columns]
    if (untreated.groupby(SCENARIO).nunique() > 1).any().any():
        raise ValueError('Inconsistent untreated diagnostic across policies or budgets')
    untreated = untreated.drop_duplicates(SCENARIO).copy()
    untreated['depth_group'] = untreated.untreated_waves.map(depth_group)
    untreated.to_csv(output/'untreated_scenarios.csv', index=False)
    summary = raw.groupby(CELL+['ranking', 'allocation', 'risk_target', 'strategy'], dropna=False).agg(
        trials=('infected','size'), mean_infected=('infected','mean'),
        mean_infection_fraction=('infection_fraction','mean'), mean_immunized=('immunized','mean'),
        mean_utilization=('utilization','mean'), mean_initial_spend=('initial_spend','mean'),
        mean_max_batch=('max_batch','mean'), multi_node_batch_fraction=('max_batch',lambda x:(x>1).mean()),
        fraction_with_multiple_intervention_steps=('intervention_steps',lambda x:(x>1).mean()),
        mean_runtime_seconds=('runtime_seconds','mean')).reset_index()
    summary.to_csv(output/'method_summary.csv', index=False)
    trace_rows = []
    for row in raw.itertuples():
        trace = json.loads(row.allocation_trace)
        if sum(t['spent'] for t in trace) != row.immunized:
            raise ValueError('Trace spending does not match the total')
        for item in trace:
            trace_rows.append(dict(evaluation_index=row.evaluation_index,
                                  strategy=row.strategy, **item))
    # This small derived table can always be regenerated; raw.csv is the only checkpoint.
    pd.DataFrame(trace_rows).to_csv(output/'allocation_steps.csv', index=False)
    pairs = paired_outcomes(raw, config)
    pairs.to_csv(output/'paired_outbreaks.csv', index=False)
    paired_summary(pairs).to_csv(output/'paired_summary.csv', index=False)
    # A feasible upper-performance reference, not a claim the greedy policy finds it.
    containment = raw[raw.allocation == 'upfront'].copy()
    containment['containment_feasible'] = containment.budget >= containment.seed_neighbors
    containment['missed_feasible_containment'] = (containment.containment_feasible &
                                                 (containment.infected > config['seed_count']))
    containment[CELL+['trial','strategy','seed_neighbors','containment_feasible',
                     'missed_feasible_containment','infected']].to_csv(output/'containment_checks.csv',index=False)
    spread = untreated.groupby(['network','activity_floor','beta']).agg(
        scenarios=('trial','size'), mean_untreated_infected=('untreated_infected','mean'),
        spreading=('untreated_waves',lambda x:(x>0).mean()),
        four_plus_waves=('untreated_waves',lambda x:(x>=4).mean()),
        ten_plus_waves=('untreated_waves',lambda x:(x>=10).mean())).reset_index()
    spread.to_csv(output/'spread_summary.csv', index=False)
    stats = dict(evaluations=len(raw), unique_scenarios=len(untreated),
                 recorded_compute_seconds=float(raw.runtime_seconds.sum()),
                 checkpoint_bytes=(output/'raw.csv').stat().st_size)
    (output/'run_stats.json').write_text(json.dumps(stats,indent=2)+'\n')
    _plots(raw, output)


def _plots(raw, output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    for network, local in raw.groupby('network'):
        for variable, title in [('infected', 'Final infected nodes'),
                                ('immunized', 'Total immunizations'),
                                ('initial_spend', 'Immunizations before the first wave')]:
            floors, betas = sorted(local.activity_floor.unique()), sorted(local.beta.unique())
            fig, axes = plt.subplots(len(floors),len(betas),squeeze=False,
                                     figsize=(5*len(betas),3.8*len(floors)))
            for i, floor in enumerate(floors):
                for j, beta in enumerate(betas):
                    ax = axes[i,j]
                    data = local[(local.activity_floor==floor)&(local.beta==beta)]
                    for label, frame in data.groupby('strategy'):
                        means = frame.groupby('budget')[variable].mean()
                        ax.plot(means.index,means.values,marker='o',label=label)
                    ax.set(title=f'floor={floor}, beta={beta}',xlabel='Total budget cap',ylabel=title)
                    ax.legend(fontsize=7)
            fig.suptitle(f'{network}: {title} (descriptive averages across activity realizations)')
            fig.tight_layout()
            for suffix in ('png','pdf'):
                fig.savefig(output/f'{network}-{variable}.{suffix}',dpi=150)
            plt.close(fig)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    report(parser.parse_args().output)
