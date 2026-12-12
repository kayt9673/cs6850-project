"""Tune CIB spending schedules, then confirm frozen choices on fresh trials."""
import argparse
import csv
import hashlib
import itertools
import json
import os
from pathlib import Path
from time import perf_counter

import numpy as np
import pandas as pd

from .budget_policy import distinct_schedules, evaluate
from .diffusion import CascadeModel
from .experiments import _manifest, _resume_rows, _write_manifest, stream_seed
from .immunization import sample_seeds, static_immunization
from .network import generate_activities, load_dataset
from .sustained_dynamic import _exclusive_run, _pause_signals


def validate(c):
    if len(c['datasets']) != 1:
        raise ValueError('This focused schedule search requires one dataset')
    for key in ('activity_replicates','tune_trials','confirm_trials','static_plans','mc_samples','checkpoint_rows'):
        if type(c[key]) is not int or c[key]<1: raise ValueError(f'{key} must be a positive integer')
    if any(c[k]%c['static_plans'] for k in ('tune_trials','confirm_trials')):
        raise ValueError('Each stage trial count must be divisible by static_plans')
    if type(c['seed']) is not int or c['seed']<0: raise ValueError('Invalid seed')
    if not 0<c['activity_floor']<=1: raise ValueError('Invalid activity floor')
    for key in ('activities','betas','budgets','horizons','linear_slopes','exponential_rates',
                'initial_tail_fractions','two_pulse_fractions'):
        if not c[key] or len(set(c[key])) != len(c[key]): raise ValueError(f'{key} must be nonempty and distinct')
    if not set(c['activities']) <= {'exponential','power_law','negative_binomial'}: raise ValueError('Invalid activities')
    if any(not 0<=b<=1 for b in c['betas']): raise ValueError('Invalid betas')
    graph=load_dataset(c['datasets'][0])
    if any(type(b) is not int or not 1<=b<len(graph) for b in c['budgets']): raise ValueError('Invalid budget')
    for b in c['budgets']: distinct_schedules(c,b)


def policies(c,stage,selection=None):
    result={}
    for b in c['budgets']:
        options=distinct_schedules(c,b)
        if stage=='confirm':
            chosen=selection['budgets'][str(b)]
            labels={chosen['overall'],*chosen['families'].values(),f'schedule_{b}'}
            if not labels <= options.keys(): raise ValueError('Selection contains an unknown schedule')
            options={k:v for k,v in options.items() if k in labels}
        result[b]=options
    return result


def load_selection(path,c,metadata):
    path=Path(path)
    selection=json.loads(path.read_text())
    if selection.get('schema') != 'cib_schedule_selection_v1' or selection['config'] != c:
        raise ValueError('Selection/configuration mismatch')
    source_manifest=json.loads((path.parent/'manifest.json').read_text())
    if source_manifest.get('stage')!='tune': raise ValueError('Selection requires tuning results')
    for k in ('config','inputs','code','versions','python'):
        if source_manifest[k]!=metadata[k]: raise ValueError(f'Tuning/current {k} mismatch')
    raw_path=path.parent/'raw.csv'
    if hashlib.sha256(raw_path.read_bytes()).hexdigest()!=selection['tuning_raw_sha256']:
        raise ValueError('Tuning data changed after selection')
    # Recompute selections from tuning only, rejecting hand-edited winners.
    from .budget_reporting import select_schedules
    expected=select_schedules(pd.read_csv(raw_path),c)
    if expected!=selection['budgets']: raise ValueError('Selected schedules do not match tuning results')
    return selection


def run(c,stage,output=None,resume=None,selection_path=None):
    validate(c)
    if stage not in ('tune','confirm'): raise ValueError('Unknown stage')
    if (output is None)==(resume is None): raise ValueError('Choose output or resume')
    metadata=_manifest(c,c['datasets'])
    selection=load_selection(selection_path,c,metadata) if stage=='confirm' else None
    if stage=='tune' and selection_path: raise ValueError('Tuning cannot consume a selection')
    options=policies(c,stage,selection)
    metadata.update(experiment='cib_schedule_search_v1',stage=stage,selection=selection)
    total=(len(c['activities'])*c['activity_replicates']*len(c['betas'])*c[f'{stage}_trials']*
           sum(1+len(v) for v in options.values()))
    destination=Path(resume or output)
    if resume is None: destination.mkdir(parents=True,exist_ok=False)
    if not destination.is_dir(): raise FileNotFoundError(destination)
    with _exclusive_run(destination):
        if resume:
            if json.loads((destination/'manifest.json').read_text())!=metadata:
                raise ValueError('Resume manifest differs from config, code, selection, inputs, or environment')
        else: _write_manifest(destination/'manifest.json',metadata)
        saved,logged,header=_resume_rows(destination/'raw.csv',total)
        print(f'{stage}: {destination.resolve()}\nProgress: {saved}/{total} ({100*saved/total:.1f}%)',flush=True)
        print('Ctrl+C pauses after the current evaluation. Use --resume with this folder.',flush=True)
        if saved<total:
            with _pause_signals() as pause:
                saved=_evaluate(c,stage,options,destination,saved,logged,header,total,pause)
            if saved<total:
                print(f'Paused: {saved}/{total} rows saved.',flush=True)
                return destination
        from .budget_reporting import report
        report(destination)
        print(f'{stage} complete: {destination.resolve()}',flush=True)
    return destination


def _evaluate(c,stage,options,out,saved,logged,header,total,pause):
    trials=c[f'{stage}_trials'];index=0;completed=saved
    started=last=perf_counter();last_pct=saved*20//total
    pending=[];writer=None
    with (out/'raw.csv').open('a',newline='') as stream:
        def flush():
            if pending:
                writer.writerows(pending);stream.flush();os.fsync(stream.fileno());pending.clear()
        try:
            spec=c['datasets'][0];graph=load_dataset(spec);name=spec.get('name',Path(spec['path']).stem)
            for distribution,replicate in itertools.product(c['activities'],range(c['activity_replicates'])):
                activity_seed=stream_seed(c['seed'],name,distribution,replicate,'activities')
                activities=generate_activities(graph,distribution,np.random.default_rng(activity_seed),c['activity_floor'])
                snapshot=out/f'activities-{activity_seed}.csv'
                if not snapshot.exists():
                    pd.DataFrame({'node':list(graph),'activity':[activities[v] for v in graph]}).to_csv(snapshot,index=False)
                for beta,budget in itertools.product(c['betas'],c['budgets']):
                    model=CascadeModel(graph,activities,beta)
                    methods=[('static_cib',None),*options[budget].items()]
                    cache={}
                    for trial in range(trials):
                        if pause[0]: return completed
                        if index+len(methods)<=saved:
                            index+=len(methods);continue
                        evaluation_seed=stream_seed(c['seed'],stage,name,distribution,replicate,beta,trial,'evaluation')
                        rng=np.random.default_rng(evaluation_seed)
                        seeds=sample_seeds(model,rng,1,'uniform',activities)
                        live=model.scenario(rng)
                        untreated=model.finish(model.initial(seeds),(),live)
                        for label,counts in methods:
                            if pause[0]: return completed
                            index+=1
                            if index<=saved: continue
                            plan_id=trial%c['static_plans']
                            planning_seconds=0.;actual_planning_seconds=0.
                            if label=='static_cib':
                                seed=stream_seed(c['seed'],stage,name,distribution,replicate,beta,budget,plan_id,'static-plan')
                                if plan_id not in cache:
                                    began=perf_counter()
                                    protected=static_immunization(model,activities,budget,strategy='hybrid',alpha=0.,
                                        seed=seed,samples=c['mc_samples'],seed_count=1,seed_distribution='uniform')
                                    actual_planning_seconds=perf_counter()-began
                                    cache[plan_id]=protected
                                    if seed not in logged: planning_seconds=actual_planning_seconds
                                protected=cache[plan_id]
                                began=perf_counter()
                                state=model.finish(model.initial(seeds,protected),protected,live)
                                trace=[]
                                mode='static';initial_spend=len(protected)
                            else:
                                seed=stream_seed(c['seed'],stage,name,distribution,replicate,beta,budget,trial,'dynamic-plan')
                                began=perf_counter()
                                state,protected,trace=evaluate(model,activities,seeds,live,counts,seed,c['mc_samples'])
                                mode='dynamic';initial_spend=trace[0]['spent'] if trace else 0
                            elapsed=perf_counter()-began
                            row=dict(evaluation_index=index,stage=stage,network=name,activity=distribution,
                                activity_replicate=replicate,activity_seed=activity_seed,beta=beta,budget=budget,
                                trial=trial,mode=mode,strategy=label,plan_id=plan_id,planning_seed=seed,
                                evaluation_seed=evaluation_seed,infected=len(state.infected),
                                infection_fraction=len(state.infected)/len(graph),immunized=len(protected),
                                initial_spend=initial_spend,unused_budget=budget-len(protected),
                                seed_protected=bool(seeds & protected),waves=max(0,state.steps-1),
                                untreated_infected=len(untreated.infected),untreated_waves=max(0,untreated.steps-1),
                                allocation=json.dumps(counts),allocation_trace=json.dumps(trace,separators=(',',':')),
                                runtime_seconds=elapsed,planning_seconds=planning_seconds,
                                actual_planning_seconds=actual_planning_seconds)
                            if writer is None:
                                writer=csv.DictWriter(stream,fieldnames=row.keys())
                                if not header: writer.writeheader();header=True
                            pending.append(row);completed+=1
                            if len(pending)>=c['checkpoint_rows']:flush()
                            now=perf_counter();pct=completed*20//total
                            if pct>last_pct or now-last>=30 or completed==total:
                                eta=(now-started)/(completed-saved)*(total-completed)/60
                                print(f'Progress: {100*completed/total:.1f}% ({completed}/{total}); '
                                      f'{distribution}, beta={beta}, B={budget}; ETA ~{eta:.1f} min',flush=True)
                                last=now;last_pct=pct
        except KeyboardInterrupt:
            print('Interrupted; saving completed evaluations.',flush=True)
        finally:flush()
    return completed


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True)
    parser.add_argument('--stage',choices=['tune','confirm'],required=True)
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--output');group.add_argument('--resume')
    parser.add_argument('--selection',help='Tuning selection.json, required for confirmation')
    args=parser.parse_args()
    if args.stage=='confirm' and not args.selection:parser.error('Confirmation requires --selection')
    run(json.loads(Path(args.config).read_text()),args.stage,args.output,args.resume,args.selection)
