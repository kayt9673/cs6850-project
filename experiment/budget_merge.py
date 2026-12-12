"""Validate and merge completed family partitions without rerunning simulations."""
import argparse
import hashlib
import itertools
import json
from pathlib import Path
import shutil
import tempfile

import pandas as pd
from .budget_policy import SCHEDULE_FAMILIES,families
from .budget_experiment import load_selection,policies
from .budget_reporting import CELL,SCENARIO,read_validated,report
from .experiments import _manifest,_write_manifest

KEY=CELL+['trial','strategy']
TIMINGS=['runtime_seconds','planning_seconds','actual_planning_seconds']


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(raw,c,stage,selection):
    """Restore the original unsplit runner's ordering and evaluation indices."""
    options=policies(c,stage,selection)
    spec=c['datasets'][0];name=spec.get('name',Path(spec['path']).stem)
    keys=[]
    for activity,replicate,beta,budget in itertools.product(c['activities'],range(c['activity_replicates']),c['betas'],c['budgets']):
        for trial in range(c[f'{stage}_trials']):
            keys.extend((name,activity,replicate,beta,budget,trial,s) for s in ['static_cib',*options[budget]])
    indexed=raw.set_index(KEY)
    expected=pd.MultiIndex.from_tuples(keys,names=KEY)
    if indexed.index.has_duplicates or set(indexed.index)!=set(expected):
        raise ValueError('Merged outcomes do not cover the complete experiment')
    result=indexed.reindex(expected).reset_index()[raw.columns]
    result['evaluation_index']=range(1,len(result)+1)
    return result


def combine_rows(frames,c,stage,selection):
    if any(list(f.columns)!=list(frames[0].columns) for f in frames):raise ValueError('CSV schemas differ')
    all_rows=pd.concat(frames,ignore_index=True)
    # Baselines and schedules with identical integer quotas may occur in both
    # partitions. Compare every scientific field, allowing only timings/indices
    # to differ, before keeping one copy.
    scientific=[col for col in all_rows if col not in TIMINGS+['evaluation_index']]
    duplicates=all_rows[all_rows.duplicated(KEY,keep=False)]
    if (duplicates.groupby(KEY)[[col for col in scientific if col not in KEY]].nunique(dropna=False)>1).any().any():
        raise ValueError('Shared outcomes disagree between computers; cannot combine')
    if (all_rows.groupby(SCENARIO)[['activity_seed','evaluation_seed','untreated_infected','untreated_waves']].nunique()>1).any().any():
        raise ValueError('Outbreak scenarios differ between computers')
    return canonical(all_rows.drop_duplicates(KEY,keep='first'),c,stage,selection)


def merge(part_a,part_b,output):
    roots=[Path(part_a),Path(part_b)];destination=Path(output)
    if destination.exists():raise FileExistsError(f'Choose a new output directory: {destination}')
    records=[];common=None;covered=set();provenance=[]
    for root in roots:
        tune,tr=read_validated(root/'tune');confirm,cr=read_validated(root/'confirm')
        if tune['stage']!='tune' or confirm['stage']!='confirm':raise ValueError('Incorrect stage directories')
        c=tune['config'];fs=set(families(c))
        if covered & fs:raise ValueError('Family partitions overlap')
        covered |= fs
        base={k:v for k,v in c.items() if k!='schedule_families'}
        if common is None:common=base
        elif base!=common:raise ValueError('Experimental configurations differ beyond schedule families')
        current=_manifest(c,c['datasets'])
        for manifest in (tune,confirm):
            if manifest.get('experiment')!='cib_schedule_search_v1':raise ValueError('Unknown experiment type')
            for key in ('config','inputs','code','versions','python'):
                if manifest[key]!=current[key]:raise ValueError(f'Incompatible {key} in {root}; use identical code, data and environment')
        selected=load_selection(root/'tune/selection.json',c,current)
        if confirm['selection']!=selected:raise ValueError('Confirmation did not use the frozen tuning selection')
        # Compare the saved activity realizations as well as per-row seeds.
        for stage,raw in [('tune',tr),('confirm',cr)]:
            for seed in raw.activity_seed.unique():
                file=root/stage/f'activities-{seed}.csv'
                if not file.is_file():raise ValueError(f'Missing activity snapshot: {file}')
        records.append((root,tune,confirm,tr,cr))
        provenance.append(dict(path=str(root.resolve()),families=list(families(c)),
            tune_raw_sha256=digest(root/'tune/raw.csv'),confirm_raw_sha256=digest(root/'confirm/raw.csv'),
            tune_manifest_sha256=digest(root/'tune/manifest.json'),confirm_manifest_sha256=digest(root/'confirm/manifest.json'),
            selection_sha256=digest(root/'tune/selection.json'),
            measured_seconds={stage:{col:float(raw[col].sum()) for col in TIMINGS}
                              for stage,raw in [('tune',tr),('confirm',cr)]}))
    if covered!=set(SCHEDULE_FAMILIES):raise ValueError('Partitions do not cover all schedule families')
    snapshots={}
    for root,_,_,tr,cr in records:
        for stage,raw in [('tune',tr),('confirm',cr)]:
            for seed in raw.activity_seed.unique():
                file=root/stage/f'activities-{seed}.csv';checksum=digest(file)
                if file.name in snapshots and snapshots[file.name][0]!=checksum:
                    raise ValueError('Activity snapshots differ between runs')
                snapshots[file.name]=(checksum,file)
    metadata=_manifest(common,common['datasets'])
    merged_tune=combine_rows([r[3] for r in records],common,'tune',None)
    # Build in a temporary sibling, publishing only after both reports succeed.
    # Failure never alters source runs and leaves no partial destination.
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.schedule-merge-',dir=destination.parent) as temp:
        work=Path(temp)/'combined';work.mkdir()
        selection=None
        for stage in ('tune','confirm'):
            out=work/stage;out.mkdir()
            raw=merged_tune if stage=='tune' else combine_rows([r[4] for r in records],common,stage,selection)
            manifest=dict(metadata,experiment='cib_schedule_search_v1',stage=stage,selection=selection,
                          merged_sources=provenance)
            _write_manifest(out/'manifest.json',manifest)
            raw.to_csv(out/'raw.csv',index=False)
            for name,(_,source) in snapshots.items():shutil.copy2(source,out/name)
            report(out)
            if stage=='tune':selection=json.loads((out/'selection.json').read_text())
        (work/'merge_provenance.json').write_text(json.dumps(dict(sources=provenance,
            note='Shared outcomes were checked and deduplicated. Retained row timings come from the first source; source timing sums include duplicated work.'),indent=2)+'\n')
        work.rename(destination)
    print(f'Combined results: {destination.resolve()}\nMain confirmation plot: {destination.resolve()}/confirm/performance.png',flush=True)
    return destination


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--part-a',required=True,help='Completed partition root containing tune/ and confirm/')
    p.add_argument('--part-b',required=True,help='Completed partition root containing tune/ and confirm/')
    p.add_argument('--output',required=True,help='New combined output directory')
    a=p.parse_args();merge(a.part_a,a.part_b,a.output)
