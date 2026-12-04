"""Paired immediate-versus-adaptive experiment with compact pause/resume.

Run from the repository root. Ctrl+C pauses after the current policy evaluation.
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

from .allocation import METHODS, OPTIONAL_METHODS, InitialPlan, evaluate_policy, containment_check
from .diffusion import CascadeModel, node_key
from .experiments import create_run_directory, stream_seed
from .immunization import sample_seeds
from .network import load_dataset, generate_activities
from .ranking import calculate_ar
from .run_support import _manifest, _write_manifest, _resume_rows, _exclusive_run, _pause_signals


def validate(config):
    for key in ('activity_replicates', 'trials', 'mc_samples', 'per_step', 'checkpoint_rows'):
        if type(config.get(key)) is not int or config[key] < 1:
            raise ValueError(f'{key} must be a positive integer')
    if type(config.get('seed')) is not int or config['seed'] < 0:
        raise ValueError('seed must be a nonnegative integer')
    budgets = config['budgets']
    if (not budgets or any(type(b) is not int or b < 1 for b in budgets)
            or budgets != sorted(set(budgets))):
        raise ValueError('budgets must be distinct positive integers in ascending order')
    betas = config['betas']
    if (not betas or len(set(betas)) != len(betas) or
            any(not math.isfinite(b) or not 0 <= b <= 1 for b in betas)):
        raise ValueError('betas must be distinct finite values in [0, 1]')
    methods = config['methods']
    if (not methods or len(set(methods)) != len(methods) or
            not set(methods) <= set(METHODS + OPTIONAL_METHODS)):
        raise ValueError('Unknown or repeated method')
    if not {'upfront_cib', 'adaptive_cib'} <= set(methods):
        raise ValueError('Include both upfront_cib and adaptive_cib for the principal contrast')
    activities = config['activities']
    if (not activities or len(set(activities)) != len(activities) or
            not set(activities) <= {'exponential', 'power_law', 'negative_binomial'}):
        raise ValueError('Unknown or repeated activity distribution')
    if not math.isfinite(config['activity_floor']) or not 0 < config['activity_floor'] <= 1:
        raise ValueError('activity_floor must be in (0, 1]')
    if not math.isfinite(config['mig_threshold']) or config['mig_threshold'] < 0:
        raise ValueError('mig_threshold must be finite and nonnegative')
    if not config['datasets']:
        raise ValueError('Configure at least one dataset')
    names = [s.get('name', Path(s['path']).stem) for s in config['datasets']]
    if len(set(names)) != len(names):
        raise ValueError('Dataset names must be unique')
    # Load before creating a run, so malformed datasets/budgets fail in preflight.
    for spec in config['datasets']:
        graph = load_dataset(spec)
        if budgets[-1] > len(graph)-1:
            raise ValueError('Budget exceeds susceptible population after the initial infection')


def evaluation_count(config):
    return (len(config['datasets'])*len(config['activities'])*config['activity_replicates']*
            len(config['betas'])*config['trials']*len(config['budgets'])*len(config['methods']))


def run(config, resume=None, output=None):
    validate(config)
    if resume is not None and output is not None:
        raise ValueError('Choose output or resume, not both')
    total = evaluation_count(config)
    metadata = _manifest(config, config['datasets'])
    metadata['experiment'] = 'adaptive_upfront_v1'
    if resume is not None:
        destination = Path(resume)
        if not destination.is_dir():
            raise FileNotFoundError(destination)
    elif output is None:
        destination = create_run_directory()
    else:
        destination = Path(output)
        destination.mkdir(parents=True, exist_ok=False)
    with _exclusive_run(destination):
        manifest = destination/'manifest.json'
        if resume is not None:
            if not manifest.exists() or json.loads(manifest.read_text()) != metadata:
                raise ValueError('Resume manifest differs from current config, inputs, code, or environment')
        else:
            _write_manifest(manifest, metadata)
        saved, _, header = _resume_rows(destination/'raw.csv', total)
        print(f'{"Resuming" if resume else "Saving results to"} {destination.resolve()}', flush=True)
        print(f'Progress: {100*saved/total:.2f}% ({saved:,}/{total:,} evaluations)', flush=True)
        print(f'Pause with Ctrl+C; resume with the same config and --resume {destination}', flush=True)
        if saved < total:
            with _pause_signals() as pause:
                saved = _evaluate(config, destination, saved, header, total, pause)
            if saved < total:
                print(f'Paused: {saved:,}/{total:,} evaluations saved.', flush=True)
                return destination
        print('Evaluations complete; generating paired tables and crossover plots...', flush=True)
        from .allocation_reporting import report
        report(destination)
        print(f'Run complete. Results: {destination.resolve()}', flush=True)
    return destination


def _evaluate(c, output, saved, header, total, pause):
    started = perf_counter()
    last_time, last_step = started, saved*20//total
    completed, index = saved, 0
    pending = []
    per_trial = len(c['budgets'])*len(c['methods'])
    with (output/'raw.csv').open('a', newline='', encoding='utf-8') as stream:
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
                name = spec.get('name', Path(spec['path']).stem)
                for distribution, replicate in itertools.product(c['activities'], range(c['activity_replicates'])):
                    activity_seed = stream_seed(c['seed'], name, distribution, replicate, 'activities')
                    activities = generate_activities(graph, distribution, np.random.default_rng(activity_seed),
                                                     c['activity_floor'])
                    # Rewrite atomically, repairing any snapshot interrupted on creation.
                    snapshot = output/f'activities-{activity_seed}.csv'
                    temporary = snapshot.with_suffix('.csv.tmp')
                    pd.DataFrame({'node': list(graph), 'activity': [activities[v] for v in graph]}).to_csv(
                        temporary, index=False)
                    temporary.replace(snapshot)
                    ar = calculate_ar(graph, activities, 'degree')
                    for beta in c['betas']:
                        model = CascadeModel(graph, activities, beta)
                        for trial in range(c['trials']):
                            if pause[0]:
                                return completed
                            if index+per_trial <= saved:
                                index += per_trial
                                continue
                            labels = (name, distribution, replicate, beta, trial)
                            evaluation_seed = stream_seed(c['seed'], *labels, 'evaluation')
                            # The CIB seed excludes method AND budget: first choices
                            # match at B=1, and greedy initial plans are reusable prefixes.
                            planning_seed = stream_seed(c['seed'], *labels, 'cib-planning')
                            rng = np.random.default_rng(evaluation_seed)
                            sources = sample_seeds(model, rng, 1, 'uniform', activities)
                            source = next(iter(sources))
                            initial = model.initial(sources)
                            live = model.scenario(rng)
                            untreated = model.finish(initial, (), live)
                            plan = InitialPlan(model, activities, initial, planning_seed, c['mc_samples'])
                            for budget in c['budgets']:
                                feasible, contained_infected = containment_check(model, initial, live, budget)
                                for method in c['methods']:
                                    if pause[0]:
                                        return completed
                                    index += 1
                                    if index <= saved:
                                        continue
                                    cached = len(plan.nodes)
                                    began = perf_counter()
                                    state, protected, plan_cost = evaluate_policy(
                                        model, activities, initial, live, budget, method, planning_seed,
                                        c['mc_samples'], ar, c['per_step'], c['mig_threshold'], plan)
                                    compute_seconds = perf_counter()-began
                                    # Cost as if this policy were run alone, plus actual
                                    # incremental cost for the sweep. Rebuilt prefixes after
                                    # a crash count toward actual session work, not inference.
                                    reused_cost = sum(plan.costs[:min(cached, budget)]) if method in (
                                        'upfront_cib', 'delayed_cib') else 0.
                                    if not initial.infected <= state.infected or protected & state.infected:
                                        raise AssertionError('Invalid immunization state')
                                    if len(state.infected) > len(untreated.infected):
                                        raise AssertionError('Intervention exceeds paired untreated spread')
                                    row = dict(evaluation_index=index, network=name, nodes=len(graph),
                                        edges=graph.number_of_edges(), activity=distribution,
                                        activity_replicate=replicate, activity_seed=activity_seed, beta=beta,
                                        budget=budget, budget_fraction=budget/len(graph), trial=trial,
                                        method=method, mode='upfront' if method.startswith('upfront') else 'adaptive',
                                        strategy=method.split('_')[-1], initial_seed=source,
                                        seed_degree=graph.degree(source), evaluation_seed=evaluation_seed,
                                        planning_seed=planning_seed, infected=len(state.infected),
                                        infection_fraction=len(state.infected)/len(graph),
                                        immunized=len(protected), utilization=len(protected)/budget,
                                        protected_nodes=json.dumps(sorted(protected, key=node_key), separators=(',', ':')),
                                        steps=state.steps, waves=max(0, state.steps-1),
                                        untreated_infected=len(untreated.infected),
                                        untreated_waves=max(0, untreated.steps-1),
                                        containment_feasible=int(feasible), containment_infected=contained_infected,
                                        runtime_seconds=compute_seconds+reused_cost,
                                        compute_seconds=compute_seconds, initial_planning_seconds=plan_cost,
                                        mc_samples=c['mc_samples'], per_step=c['per_step'],
                                        mig_threshold=c['mig_threshold'])
                                    if writer is None:
                                        writer = csv.DictWriter(stream, fieldnames=row.keys())
                                        if not header:
                                            writer.writeheader()
                                            header = True
                                    pending.append(row)
                                    completed += 1
                                    if len(pending) >= c['checkpoint_rows']:
                                        flush()
                                    now = perf_counter()
                                    step = completed*20//total
                                    if step > last_step or now-last_time >= 30 or completed == total:
                                        eta = (now-started)/(completed-saved)*(total-completed)
                                        print(f'Progress: {100*completed/total:.2f}% '
                                              f'({completed:,}/{total:,}); {name}, {distribution}, '
                                              f'replicate {replicate+1}, beta={beta}, B={budget}; '
                                              f'elapsed {(now-started)/60:.1f} min; '
                                              f'rough ETA {eta/60:.1f} min', flush=True)
                                        last_time, last_step = now, step
        except KeyboardInterrupt:
            print('\nInterrupted; saving completed policy evaluations.', flush=True)
        finally:
            flush()
    return completed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--resume', metavar='OUTPUT_DIR')
    group.add_argument('--output', metavar='NEW_OUTPUT_DIR', help='Defaults to the next output/N folder')
    args = parser.parse_args()
    run(json.loads(Path(args.config).read_text()), resume=args.resume, output=args.output)


if __name__ == '__main__':
    main()
