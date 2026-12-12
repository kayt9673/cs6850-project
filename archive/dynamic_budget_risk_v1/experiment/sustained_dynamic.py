"""Focused, resumable dynamic immunization under sustained-spread conditions.

Run from the repository root with --config configs/sustained_dynamic.json.
Ctrl+C requests a pause after the current method finishes; --resume continues it.
"""
import argparse
from contextlib import contextmanager
import csv
import fcntl
import itertools
import json
import math
import os
from pathlib import Path
import signal
from time import perf_counter

import numpy as np
import pandas as pd

from .diffusion import CascadeModel
from .experiments import (create_run_directory, stream_seed, _manifest,
                          _resume_rows, _write_manifest)
from .immunization import dynamic_immunization, sample_seeds
from .network import generate_activities, load_dataset
from .ranking import calculate_ar


METHODS = {'ar', 'mig', 'cib'}


def validate(config):
    for key in ('trials', 'activity_replicates', 'mc_samples', 'per_step',
                'seed_count', 'checkpoint_rows'):
        value = config.get(key)
        if type(value) is not int or value < 1:
            raise ValueError(f'{key} must be a positive integer')
    if type(config.get('seed')) is not int or config['seed'] < 0:
        raise ValueError('seed must be a nonnegative integer')
    for key in ('betas', 'budget_fractions'):
        values = config[key]
        if (not values or len(set(values)) != len(values) or
                any(not math.isfinite(x) or not 0 <= x <= 1 for x in values)):
            raise ValueError(f'{key} must contain distinct finite values in [0, 1]')
    methods = config['methods']
    if not methods or len(set(methods)) != len(methods) or not set(methods) <= METHODS:
        raise ValueError('methods must be distinct entries from ar, mig, cib')
    distributions = config['activities']
    if (not distributions or len(set(distributions)) != len(distributions) or
            not set(distributions) <= {'exponential', 'power_law', 'negative_binomial'}):
        raise ValueError('Configure distinct supported activity distributions')
    if not math.isfinite(config['activity_floor']) or not 0 < config['activity_floor'] <= 1:
        raise ValueError('activity_floor must be in (0, 1]')
    threshold = config.get('mig_threshold', 0.)
    if not math.isfinite(threshold) or threshold < 0:
        raise ValueError('mig_threshold must be finite and nonnegative')
    if config.get('candidate_policy', 'all') not in ('all', 'frontier'):
        raise ValueError('Unknown candidate policy')
    if config.get('seed_distribution', 'uniform') not in ('uniform', 'activity'):
        raise ValueError('Unknown seed distribution')
    datasets = config['datasets']
    if not datasets:
        raise ValueError('Configure at least one dataset')
    names = [s.get('name', Path(s['path']).stem) for s in datasets]
    if len(set(names)) != len(names):
        raise ValueError('Dataset names must be unique')
    for spec in datasets:
        for key in ('path', 'nodes_path'):
            if spec.get(key) and not Path(spec[key]).is_file():
                raise FileNotFoundError(spec[key])


def evaluation_count(config):
    return (len(config['datasets']) * len(config['activities']) *
            config['activity_replicates'] * len(config['betas']) *
            config['trials'] * len(config['budget_fractions']) * len(config['methods']))


@contextmanager
def _exclusive_run(output):
    # Advisory lock is released by the OS even after SIGKILL. Never unlink it:
    # unlinking would let another process lock a different inode at this path.
    with (output / '.run.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError(f'Another process is already using {output}') from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


@contextmanager
def _pause_signals():
    requested = [False]

    def handler(signum, frame):
        if requested[0]:
            raise KeyboardInterrupt
        requested[0] = True
        print('\nPause requested; finishing the current method and saving results. '
              'Press Ctrl+C again to abandon the unfinished method.', flush=True)

    previous = {s: signal.signal(s, handler) for s in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield requested
    finally:
        for s, old in previous.items():
            signal.signal(s, old)


def run(config, resume=None, output=None):
    validate(config)
    if resume is not None and output is not None:
        raise ValueError('Use either output or resume, not both')
    total = evaluation_count(config)
    metadata = _manifest(config, config['datasets'])
    metadata['experiment'] = 'sustained_dynamic_v1'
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
        from .sustained_reporting import report
        report(destination)
        print(f'Run complete. Results: {destination.resolve()}', flush=True)
    return destination


def _evaluate(c, output, saved, has_header, total, pause):
    started = perf_counter()
    last_time, last_step = started, saved * 20 // total
    completed, index = saved, 0
    pending = []
    per_trial = len(c['budget_fractions']) * len(c['methods'])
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
                for distribution, replicate in itertools.product(
                        c['activities'], range(c['activity_replicates'])):
                    activity_seed = stream_seed(c['seed'], name, distribution, replicate, 'activities')
                    activities = generate_activities(graph, distribution,
                        np.random.default_rng(activity_seed), c['activity_floor'])
                    snapshot = output / f'activities-{activity_seed}.csv'
                    if not snapshot.exists():
                        pd.DataFrame({'node': list(graph),
                                      'activity': [activities[v] for v in graph]}).to_csv(snapshot, index=False)
                    ar = calculate_ar(graph, activities, c.get('centrality', 'degree'))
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
                                                          replicate, beta, trial, 'evaluation')
                            rng = np.random.default_rng(evaluation_seed)
                            sources = sample_seeds(model, rng, c['seed_count'],
                                                   c['seed_distribution'], activities)
                            live = model.scenario(rng)
                            untreated = model.finish(model.initial(sources), (), live)
                            for fraction, method in itertools.product(c['budget_fractions'], c['methods']):
                                if pause[0]:
                                    return completed
                                index += 1
                                if index <= saved:
                                    continue
                                budget = min(len(graph), int(math.floor(fraction * len(graph) + .5)))
                                plan_seed = stream_seed(c['seed'], name, distribution, replicate,
                                    beta, fraction, trial, method, 'planning')
                                strategy, alpha = ('hybrid', 0.) if method == 'cib' else (method, .5)
                                began = perf_counter()
                                state, protected = dynamic_immunization(model, activities, sources, live,
                                    budget, strategy=strategy, alpha=alpha, seed=plan_seed, ar=ar,
                                    per_step=c['per_step'], policy=c['candidate_policy'],
                                    mig_threshold=c['mig_threshold'], samples=c['mc_samples'],
                                    seed_count=c['seed_count'], seed_distribution=c['seed_distribution'])
                                row = dict(evaluation_index=index, network=name, nodes=len(graph),
                                    edges=graph.number_of_edges(), activity=distribution,
                                    activity_replicate=replicate, activity_seed=activity_seed,
                                    beta=beta, budget_fraction=fraction, budget=budget, mode='dynamic',
                                    method=method, strategy=strategy, alpha=0. if method == 'cib' else None,
                                    trial=trial, evaluation_seed=evaluation_seed, planning_seed=plan_seed,
                                    infected=len(state.infected), infection_fraction=len(state.infected)/len(graph),
                                    immunized=len(protected), utilization=len(protected)/budget if budget else 0.,
                                    steps=state.steps, waves=max(0, state.steps-1),
                                    untreated_infected=len(untreated.infected),
                                    untreated_waves=max(0, untreated.steps-1),
                                    runtime_seconds=perf_counter()-began, mc_samples=c['mc_samples'],
                                    per_step=c['per_step'], candidate_policy=c['candidate_policy'])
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
                                          f'replicate {replicate+1}, beta={beta}; '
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
