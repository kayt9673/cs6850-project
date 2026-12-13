"""Plot final infections and actual spending for frozen confirmation strategies."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


LABELS = {
    'static': 'Static CIB', 'immediate': 'Immediate CIB',
    'uniform': 'Uniform', 'linear': 'Linear', 'exponential': 'Exponential',
    'initial_tail': 'Initial + gradual reserve', 'two_pulse': 'Two-batch',
}
COLORS = {
    'static': '#7f7f7f', 'immediate': '#1f77b4', 'uniform': '#e377c2',
    'linear': '#9467bd', 'exponential': '#2ca02c',
    'initial_tail': '#d62728', 'two_pulse': '#8c564b',
}
CELL = ['network', 'activity', 'activity_replicate', 'beta']


def generate(results):
    destination = Path(results) / 'confirm'
    manifest = json.loads((destination / 'manifest.json').read_text())
    if manifest['stage'] != 'confirm':
        raise ValueError('This figure requires confirmation outcomes')
    config, selection = manifest['config'], manifest['selection']
    raw = pd.read_csv(destination / 'raw.csv', usecols=CELL + [
        'budget', 'trial', 'strategy', 'infected', 'immunized'])
    expected_cells = (len(config['datasets']) * len(config['activities']) *
                      config['activity_replicates'] * len(config['betas']))
    rows = []
    for budget in config['budgets']:
        chosen = selection['budgets'][str(budget)]['families']
        strategies = {'static': 'static_cib', 'immediate': f'schedule_{budget}', **chosen}
        for family in LABELS:
            if family not in strategies:
                continue
            strategy = strategies[family]
            data = raw[(raw.budget == budget) & (raw.strategy == strategy)]
            counts = data.groupby(CELL).size()
            if (len(counts) != expected_cells or
                    not counts.eq(config['confirm_trials']).all() or
                    data.duplicated(CELL + ['trial']).any()):
                raise ValueError(f'Incomplete confirmation data for B={budget}, {family}')
            # Equal weighting across conditions matches the main performance plot.
            means = data.groupby(CELL)[['infected', 'immunized']].mean().mean()
            if not 0 <= means.immunized <= budget:
                raise ValueError('Mean expenditure exceeds the budget cap')
            rows.append(dict(budget=budget, family=family, label=LABELS[family],
                             strategy=strategy, mean_infected=means.infected,
                             mean_immunized=means.immunized, conditions=len(counts),
                             paired_outbreaks=len(data)))
    summary = pd.DataFrame(rows)
    summary.to_csv(destination / 'infections_vs_spending.csv', index=False)
    for budget, data in summary.groupby('budget', sort=False):
        fig, axes = plt.subplots(1, 2, figsize=(12, 5.6), sharey=True)
        y = np.arange(len(data))
        colors = [COLORS[family] for family in data.family]
        for ax, column, xlabel in [
            (axes[0], 'mean_infected', 'Mean final infected nodes (lower is better)'),
            (axes[1], 'mean_immunized', 'Mean immunizations actually used'),
        ]:
            ax.barh(y, data[column], color=colors, height=.65)
            ax.set_xlabel(xlabel)
            ax.set_axisbelow(True)
            ax.grid(axis='x', alpha=.18)
            limit = max(data[column].max(), budget if column == 'mean_immunized' else 0)
            ax.set_xlim(0, limit * 1.2)
            for position, value in zip(y, data[column]):
                ax.text(value + limit * .025, position, f'{value:.2f}', va='center', fontsize=9)
        axes[0].set_yticks(y, labels=data.label)
        axes[0].invert_yaxis()
        axes[1].axvline(budget, color='#333333', linestyle='--', linewidth=1,
                        label=f'Budget cap: {budget} nodes')
        axes[1].legend(loc='lower right', bbox_to_anchor=(1, 1.015),
                       borderaxespad=0, frameon=False, fontsize=9)
        fig.suptitle(f'Confirmation outcomes and actual spending — B = {budget}\n'
                     'Static and immediate CIB versus tuning-selected schedule families', fontsize=13)
        fig.text(.5, .045,
                 f'{int(data.paired_outbreaks.iloc[0]):,} paired outbreaks per strategy; '
                 f'means across {int(data.conditions.iloc[0])} activity/beta conditions. '
                 'No uncertainty intervals shown.', ha='center', fontsize=9)
        fig.text(.5, .012, 'Identical selected allocations share outcomes; family labels do not add independent trials.',
                 ha='center', fontsize=9)
        fig.tight_layout(rect=(0, .08, 1, .91))
        for extension in ('png', 'pdf'):
            fig.savefig(destination / f'infections_vs_spending_B{budget}.{extension}', dpi=180)
        plt.close(fig)
    return summary


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path,
                        default=Path(__file__).resolve().parents[2] / 'output/schedule-combined')
    args = parser.parse_args()
    result = generate(args.results)
    print(f'Generated infections/spending figures for budgets {result.budget.unique().tolist()} '
          f'in {args.results / "confirm"}')
