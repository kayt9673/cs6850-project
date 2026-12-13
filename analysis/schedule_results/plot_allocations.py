"""Show selected integer allocations as a labeled grid, without overlapping lines."""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
import numpy as np
import pandas as pd


LABELS = {
    'immediate': 'Immediate CIB',
    'uniform': 'Uniform',
    'linear': 'Linear',
    'exponential': 'Exponential',
    'initial_tail': 'Initial + reserve',
    'two_pulse': 'Two-batch',
}


def generate(results):
    output = Path(results) / 'confirm'
    manifest = json.loads((output / 'manifest.json').read_text())
    choices = manifest['selection']['budgets']
    # Saved aliases define allocations without changing or importing runner code.
    grid = json.loads((output / 'schedule_grid.json').read_text())
    allocations = {(item['budget'], item['strategy']): item['allocation'] for item in grid}
    selected = {}
    for budget in manifest['config']['budgets']:
        methods = {'immediate': f'schedule_{budget}', **choices[str(budget)]['families']}
        selected[budget] = {family: allocations[budget, methods[family]] for family in LABELS}
        for counts in selected[budget].values():
            if sum(counts) != budget or any(type(v) is not int or v < 0 for v in counts):
                raise ValueError('Invalid saved integer allocation')
    steps = max(len(counts) for schedules in selected.values() for counts in schedules.values())
    cols = 3
    rows = (len(selected) + 1 + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(15, 3.7 * rows), squeeze=False)
    fig.subplots_adjust(left=.105, right=.98, bottom=.10, top=.82, wspace=.72, hspace=.65)
    cmap = plt.get_cmap('Blues').copy()
    cmap.set_bad('#f4f5f7')
    norm = Normalize(0, 1)
    records = []
    for ax, (budget, methods) in zip(axes.flat, selected.items()):
        matrix = np.array([np.pad(counts, (0, steps-len(counts))) for counts in methods.values()])
        fractions = np.ma.masked_where(matrix == 0, matrix / budget)
        ax.imshow(fractions, cmap=cmap, norm=norm, aspect='auto')
        ax.set_xticks(range(steps), labels=[f't={t}' for t in range(steps)], fontsize=9)
        ax.xaxis.tick_top()
        ax.set_yticks(range(len(methods)), labels=[LABELS[f] for f in methods], fontsize=10)
        ax.tick_params(which='both', length=0, pad=5)
        ax.set_xticks(np.arange(-.5, steps, 1), minor=True)
        ax.set_yticks(np.arange(-.5, len(methods), 1), minor=True)
        ax.grid(which='minor', color='white', linewidth=2)
        for spine in ax.spines.values():
            spine.set_visible(False)
        distinct = len({tuple(row) for row in matrix})
        ax.set_title(f'Budget {budget}  ·  {distinct} distinct allocations', fontsize=11, loc='left', pad=30)
        for i, family in enumerate(methods):
            for t, count in enumerate(matrix[i]):
                color = '#aaaaaa' if count == 0 else ('white' if count/budget >= .45 else '#102c4a')
                ax.text(t, i, str(count) if count else '·', ha='center', va='center', color=color,
                        fontsize=12, fontweight='bold' if count else 'normal')
                records.append(dict(budget=budget, family=family, step=t, nodes=int(count), fraction=count/budget))
    legend = axes.flat[len(selected)]
    legend.set_axis_off()
    legend.text(0, 1.03, 'How to read this figure', fontsize=12, fontweight='bold', transform=legend.transAxes)
    legend.text(0, .87,
                'Number = nodes allocated at that step\n'
                'Dot = no allocation\n'
                't=0 = before transmission wave 1\n\n'
                'Identical rows are the same policy,\n'
                'even if the family names differ.\n\n'
                'Planned spending is shown. Actual spending\n'
                'stops when the outbreak ends.',
                fontsize=10, va='top', linespacing=1.5, transform=legend.transAxes)
    bar_ax = legend.inset_axes([0, -.11, .85, .065])
    bar = fig.colorbar(plt.cm.ScalarMappable(norm=norm, cmap=cmap), cax=bar_ax, orientation='horizontal')
    bar.set_ticks([0, .5, 1], labels=['0%', '50%', '100%'])
    bar.set_label('Color = share of total budget allocated at that step', fontsize=9)
    bar.ax.tick_params(labelsize=9)
    for ax in list(axes.flat)[len(selected)+1:]:
        ax.set_visible(False)
    fig.suptitle('When do the selected schedules allocate their budget?', x=.5, y=.98, fontsize=17)
    fig.text(.5, .925, 'Planned node counts per decision step · family choices frozen from tuning · all panels use the same time axis',
             ha='center', fontsize=11, color='#444444')
    fig.text(.5, .025, f'Steps 0–{steps-1} contain every selected allocation. Later planned allocations are zero; outbreaks may continue.',
             ha='center', fontsize=10, color='#444444')
    for extension in ('png', 'pdf'):
        fig.savefig(output / f'selected_allocations_grid.{extension}', dpi=180)
    plt.close(fig)
    pd.DataFrame(records).to_csv(output / 'selected_allocations_grid.csv', index=False)
    return output / 'selected_allocations_grid.png'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results', type=Path,
                        default=Path(__file__).resolve().parents[2] / 'output/schedule-combined')
    print(generate(parser.parse_args().results))
