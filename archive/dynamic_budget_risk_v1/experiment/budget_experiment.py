"""Resumable experiment comparing fixed and state-dependent budget allocation.

Run from the repository root with --config configs/dynamic_budget.json.
Ctrl+C requests a pause after the current method finishes; --resume continues it.
"""
import argparse
import csv
import itertools
import json
import math
import os
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from .diffusion import CascadeModel
from .experiments import (create_run_directory, stream_seed, _manifest,
                          _resume_rows, _write_manifest)
from .immunization import sample_seeds
from .budget_policy import evaluate, variants
from .sustained_dynamic import _exclusive_run, _pause_signals
from .network import generate_activities, load_dataset


def validate(config):
    # Reuse the existing runner's basic model/input checks with an explicit
    # translation; this experiment uses integer budgets and multiple floors.
    from .sustained_dynamic import validate as validate_base
    for key in ('activity_floors', 'risk_targets'):
        values = config[key]
        if (not values or len(set(values)) != len(values) or
                any(not math.isfinite(v) or v < 0 for v in values)):
            raise ValueError(f'{key} must contain distinct finite nonnegative values')
    if any(not 0 < v <= 1 for v in config['activity_floors']):
        raise ValueError('Activity floors must be in (0, 1]')
    budgets = config['budgets']
    if (not budgets or len(set(budgets)) != len(budgets) or
            any(type(b) is not int or b < 0 for b in budgets)):
        raise ValueError('budgets must contain distinct nonnegative integers')
    if not config['rankings'] or len(set(config['rankings'])) != len(config['rankings']) or not set(config['rankings']) <= {'cib', 'mig'}:
        raise ValueError('Configure distinct rankings from cib and mig')
    basic = dict(config, activity_floor=config['activity_floors'][0],
                 budget_fractions=[0.1], methods=config['rankings'], per_step=1)
    validate_base(basic)
    for spec in config['datasets']:
        graph = load_dataset(spec)
        if config['seed_count'] > len(graph) or max(budgets) > len(graph)-config['seed_count']:
            raise ValueError('Initial infection and budget exceed the dataset population')


def evaluation_count(config):
    return (len(config['datasets']) * len(config['activities']) *
            config['activity_replicates'] * len(config['activity_floors']) *
            len(config['betas']) * config['trials'] * len(config['budgets']) *
            len(variants(config)))


def run(config, resume=None, output=None):
    validate(config)
    if resume is not None and output is not None:
        raise ValueError('Use either output or resume, not both')
    total = evaluation_count(config)
    metadata = _manifest(config, config['datasets'])
    metadata['experiment'] = 'dynamic_budget_v1'
    if resume is not None:
        destination = Path(resume)
        if not destination.is_dir():
            raise FileNotFoundError(destination)
    elif output is not None:
        destination = Path(output)
        destination.mkdir(parents=True, exist_ok=False)
    else:
        destination = create_run_directory()

    with _exclusive_run(destination):
        manifest_path = destination / 'manifest.json'
        if resume is not None:
            if not manifest_path.is_file():
                raise ValueError('Cannot resume without manifest.json')
            if json.loads(manifest_path.read_text()) != metadata:
                raise ValueError('Resume manifest differs from current config, inputs, code, or environment')
        else:
            _write_manifest(manifest_path, metadata)
        saved, _, has_header = _resume_rows(destination / 'raw.csv', total)
        print(f'{"Resuming" if resume is not None else "Saving results to"} '
              f'{destination.resolve()}', flush=True)
        print(f'Progress: {100 * saved / total:.2f}% ({saved:,}/{total:,} evaluations)', flush=True)
        print('Pause with Ctrl+C; resume with the same config and '
              f'--resume {destination}', flush=True)
        if saved < total:
            with _pause_signals() as pause:
                saved = _evaluate(config, destination, saved, has_header, total, pause)
            if saved < total:
                print(f'Paused: {saved:,}/{total:,} evaluations saved in {destination}.', flush=True)
                return destination
        print('Evaluations complete; generating paired summaries and plots...', flush=True)
        # Reporting has no checkpoint state; a resume regenerates it entirely.
        from .budget_reporting import report
        report(destination)
        print(f'Run complete. Results: {destination.resolve()}', flush=True)
    return destination


def _evaluate(c, output, saved, has_header, total, pause):
    started = perf_counter()
    last_time, last_step = started, saved * 20 // total
    completed, index = saved, 0
    pending = []
    policies = variants(c)
    per_trial = len(c['budgets']) * len(policies)
    with (output / 'raw.csv').open('a', newline='', encoding='utf-8') as stream:
        writer = None

        def flush():
            if pending:
                writer.writerows(pending)
                stream.flush()
                os.fsync(stream.fileno())
                pending.clear()

        try:
            for spec in c['datasets']:
                graph = load_dataset(spec)
                if c['seed_count'] > len(graph):
                    raise ValueError('seed_count exceeds the dataset node count')
                name = spec.get('name', Path(spec['path']).stem)
                for distribution, replicate, floor in itertools.product(
                        c['activities'], range(c['activity_replicates']), c['activity_floors']):
                    activity_seed = stream_seed(c['seed'], name, distribution, replicate, 'activities')
                    activities = generate_activities(graph, distribution,
                        np.random.default_rng(activity_seed), floor)
                    snapshot = output / f'activities-{activity_seed}-floor-{floor:g}.csv'
                    if not snapshot.exists():
                        pd.DataFrame({'node': list(graph),
                                      'activity': [activities[v] for v in graph]}).to_csv(snapshot, index=False)
                    for beta in c['betas']:
                        model = CascadeModel(graph, activities, beta)
                        for trial in range(c['trials']):
                            if pause[0]:
                                return completed
                            if index + per_trial <= saved:
                                index += per_trial
                                continue
                            # Budgets and methods share this future; the ranking
                            # code receives only the current infection state.
                            evaluation_seed = stream_seed(c['seed'], name, distribution,
                                                          replicate, floor, beta, trial, 'evaluation')
                            rng = np.random.default_rng(evaluation_seed)
                            sources = sample_seeds(model, rng, c['seed_count'],
                                                   c['seed_distribution'], activities)
                            live = model.scenario(rng)
                            untreated = model.finish(model.initial(sources), (), live)
                            for budget, policy in itertools.product(c['budgets'], policies):
                                if pause[0]:
                                    return completed
                                index += 1
                                if index <= saved:
                                    continue
                                ranking, allocation, target, label = policy
                                # Allocation policies with the same ranker share their
                                # planning RNG. Their first common decision is identical.
                                plan_seed = stream_seed(c['seed'], name, distribution, replicate,
                                    floor, beta, budget, trial, ranking, 'planning')
                                began = perf_counter()
                                state, protected, trace = evaluate(model, activities, sources, live,
                                    budget, ranking, allocation, plan_seed, c['mc_samples'], target)
                                runtime = perf_counter()-began
                                row = dict(evaluation_index=index, network=name, nodes=len(graph),
                                    edges=graph.number_of_edges(), activity=distribution,
                                    activity_replicate=replicate, activity_seed=activity_seed,
                                    activity_floor=floor, beta=beta, budget=budget, mode='dynamic',
                                    strategy=label, ranking=ranking, allocation=allocation,
                                    risk_target=target, trial=trial, evaluation_seed=evaluation_seed,
                                    planning_seed=plan_seed, infected=len(state.infected),
                                    infection_fraction=len(state.infected)/len(graph),
                                    immunized=len(protected), utilization=len(protected)/budget if budget else 0.,
                                    initial_spend=trace[0]['spent'] if trace else 0,
                                    max_batch=max((t['spent'] for t in trace), default=0),
                                    intervention_steps=sum(t['spent']>0 for t in trace),
                                    steps=state.steps, waves=max(0, state.steps-1),
                                    untreated_infected=len(untreated.infected),
                                    untreated_waves=max(0, untreated.steps-1),
                                    seed_neighbors=len({v for u in sources for v in model.graph.neighbors(u)}-sources),
                                    allocation_trace=json.dumps(trace, separators=(',', ':')),
                                    runtime_seconds=runtime, mc_samples=c['mc_samples'])
                                if writer is None:
                                    writer = csv.DictWriter(stream, fieldnames=row.keys())
                                    if not has_header:
                                        writer.writeheader()
                                        has_header = True
                                pending.append(row)
                                completed += 1
                                if len(pending) >= c['checkpoint_rows']:
                                    flush()
                                now = perf_counter()
                                step = completed * 20 // total
                                if step > last_step or now-last_time >= 30 or completed == total:
                                    session = completed-saved
                                    eta = (now-started) / session * (total-completed)
                                    print(f'Progress: {100*completed/total:.2f}% '
                                          f'({completed:,}/{total:,}); {distribution}, '
                                          f'replicate {replicate+1}, floor={floor}, beta={beta}; '
                                          f'elapsed {(now-started)/60:.1f} min; '
                                          f'rough ETA {eta/60:.1f} min', flush=True)
                                    last_time, last_step = now, step
        except KeyboardInterrupt:
            print('\nInterrupted; saving completed methods.', flush=True)
        finally:
            flush()
    return completed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--resume', metavar='OUTPUT_DIR')
    group.add_argument('--output', metavar='NEW_OUTPUT_DIR', help='Optional new folder; defaults to output/N')
    args = parser.parse_args()
    run(json.loads(Path(args.config).read_text()), resume=args.resume, output=args.output)


if __name__ == '__main__':
    main()
