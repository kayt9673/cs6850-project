"""Selection on tuning trials only and paired confirmation summaries."""
import argparse
import hashlib
import json
import itertools
from pathlib import Path
import numpy as np
import pandas as pd
from .budget_policy import grid,distinct_schedules,SCHEDULE_FAMILIES,families
from .sustained_reporting import _critical95

CELL=['network','activity','activity_replicate','beta','budget']
SCENARIO=['network','activity','activity_replicate','beta','trial']
SEEDS=['activity_seed','evaluation_seed','planning_seed']


def select_schedules(raw,c):
    if set(raw.stage) != {'tune'}:raise ValueError('Selection must use tuning data only')
    result={}
    for b in c['budgets']:
        means=raw[(raw.budget==b)&(raw['mode']=='dynamic')].groupby('strategy').infected.mean()
        options=distinct_schedules(c,b)
        if set(means.index)!=set(options):raise ValueError('Tuning schedule grid is incomplete')
        # Equal sample counts make these means equally weighted over configured
        # activity distributions, realizations and betas.
        immediate=f'schedule_{b}'
        key=lambda name:(float(means[name]),0 if name==immediate else 1,name)
        winners={}
        for family in families(c):
            names={a['strategy'] for a in grid(c,b) if a['family']==family}
            winners[family]=min(names,key=key)
        result[str(b)]=dict(overall=min(options,key=key),families=winners)
    return result


def comparisons(raw,c,selection):
    rows=[]
    for b in c['budgets']:
        local=raw[raw.budget==b]
        immediate=f'schedule_{b}'
        if selection:
            chosen=selection['budgets'][str(b)]
            treatments=sorted({chosen['overall'],*chosen['families'].values(),immediate})
        else:treatments=sorted(set(local.strategy)-{'static_cib'})
        for treatment in treatments:
            for control in ('static_cib',immediate):
                if treatment==control:continue
                a=local[local.strategy==treatment];d=local[local.strategy==control]
                joined=a.merge(d,on=CELL+['trial'],suffixes=('_a','_b'),validate='one_to_one')
                if len(joined)!=len(a) or len(joined)!=len(d) or not (joined.evaluation_seed_a==joined.evaluation_seed_b).all():
                    raise ValueError('Comparison scenarios are not paired')
                for values,g in joined.groupby(CELL):
                    delta=g.infected_a-g.infected_b
                    # Static plans are reused: summarize paired differences by
                    # independent static planning replicate for this comparator.
                    units=delta.groupby(g.plan_id_b).mean() if control=='static_cib' else delta
                    n=len(units);mean=units.mean();half=_critical95(n)*units.std(ddof=1)/np.sqrt(n)
                    rows.append(dict(zip(CELL,values),treatment=treatment,control=control,
                        paired_outbreaks=len(g),independent_units=n,
                        interval_unit='static_plan' if control=='static_cib' else 'outbreak',
                        mean_delta_infected=mean,ci95_low=mean-half,ci95_high=mean+half,
                        mean_delta_immunized=(g.immunized_a-g.immunized_b).mean(),
                        wins=int((delta<0).sum()),ties=int((delta==0).sum()),losses=int((delta>0).sum())))
    return pd.DataFrame(rows)


def read_validated(output):
    """Require every expected cell, strategy and trial before selection or merging."""
    output=Path(output);manifest=json.loads((output/'manifest.json').read_text());c=manifest['config']
    from .budget_experiment import policies
    stage=manifest['stage'];selection=manifest['selection']
    if stage not in ('tune','confirm'):raise ValueError('Unknown run stage')
    options=policies(c,stage,selection)
    total=len(c['activities'])*c['activity_replicates']*len(c['betas'])*c[f'{stage}_trials']*sum(1+len(v) for v in options.values())
    raw=pd.read_csv(output/'raw.csv',dtype={k:'uint64' for k in SEEDS},float_precision='round_trip',keep_default_na=False)
    if len(raw)!=total or raw.evaluation_index.tolist()!=list(range(1,total+1)):raise ValueError('Incomplete run')
    if set(raw.stage)!={stage}:raise ValueError('Incorrect row stage')
    if raw.duplicated(CELL+['trial','strategy']).any():raise ValueError('Duplicate outcomes')
    if raw.isna().any().any() or raw.eq('').any().any():raise ValueError('Missing outcome values')
    if (raw.immunized>raw.budget).any() or (raw.infected>raw.untreated_infected).any():raise ValueError('Invalid outcomes')
    if not (raw.trial.eq(raw.trial.astype(int)) & raw.trial.ge(0) & raw.trial.lt(c[f'{stage}_trials'])).all():
        raise ValueError('Invalid trial identifiers')
    spec=c['datasets'][0];network=spec.get('name',Path(spec['path']).stem)
    expected=[]
    for activity,replicate,beta,budget in itertools.product(c['activities'],range(c['activity_replicates']),c['betas'],c['budgets']):
        expected.extend((network,activity,replicate,beta,budget,strategy) for strategy in ['static_cib',*options[budget]])
    grouped=raw.groupby(CELL+['strategy']).size()
    if set(grouped.index)!=set(expected) or not (grouped==c[f'{stage}_trials']).all():
        raise ValueError('Incomplete or unexpected experimental cells')
    for (budget,strategy),group in raw.groupby(['budget','strategy']):
        counts=None if strategy=='static_cib' else options[budget][strategy]
        mode='static' if counts is None else 'dynamic'
        if set(group['mode'])!={mode} or any(json.loads(v)!=counts for v in group.allocation.unique()):
            raise ValueError('Incorrect strategy allocation or mode')
    scenario=raw[SCENARIO+['activity_seed','evaluation_seed','untreated_infected','untreated_waves']]
    if (scenario.groupby(SCENARIO).nunique()>1).any().any():raise ValueError('Untreated scenarios differ across strategies')
    return manifest,raw


def report(output):
    output=Path(output);manifest,raw=read_validated(output);c=manifest['config']
    stage=manifest['stage'];selection=manifest['selection']
    pd.DataFrame([a for b in c['budgets'] for a in grid(c,b)]).to_json(output/'schedule_grid.json',orient='records',indent=2)
    raw.groupby(CELL+['strategy'],dropna=False).agg(trials=('trial','size'),mean_infected=('infected','mean'),
        mean_immunized=('immunized','mean'),mean_initial_spend=('initial_spend','mean'),
        mean_unused=('unused_budget','mean'),seed_protected_fraction=('seed_protected','mean')).reset_index().to_csv(output/'method_summary.csv',index=False)
    scenario=raw[SCENARIO+['evaluation_seed','untreated_infected','untreated_waves']]
    if (scenario.groupby(SCENARIO).nunique()>1).any().any():raise ValueError('Untreated scenarios differ across strategies')
    scenario.drop_duplicates(SCENARIO).to_csv(output/'untreated_scenarios.csv',index=False)
    if stage=='tune':
        selection=dict(schema='cib_schedule_selection_v1',config=c,
            tuning_raw_sha256=hashlib.sha256((output/'raw.csv').read_bytes()).hexdigest(),
            budgets=select_schedules(raw,c))
        (output/'selection.json').write_text(json.dumps(selection,indent=2)+'\n')
    comparisons(raw,c,selection if stage=='confirm' else None).to_csv(output/'paired_summary.csv',index=False)
    if stage=='confirm':
        labels=[]
        for b,chosen in selection['budgets'].items():
            for family,strategy in [('overall winner',chosen['overall']),*chosen['families'].items()]:
                labels.append(dict(budget=int(b),label=family,strategy=strategy))
        pd.DataFrame(labels).to_csv(output/'frozen_choices.csv',index=False)
    _plots(raw,c,selection,output,stage)


def _plots(raw,c,selection,output,stage):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(1,len(c['budgets']),figsize=(5*len(c['budgets']),4),squeeze=False)
    for ax,b in zip(axes[0],c['budgets']):
        selected=selection['budgets'][str(b)]
        names={'immediate':f'schedule_{b}',**selected['families']}
        for label,name in names.items():
            counts=distinct_schedules(c,b)[name];values=np.cumsum(counts)/b
            ax.step(range(len(values)),values,where='post',label=label)
        ax.set(title=f'B={b}: tuning-selected allocations',xlabel='Decision step (0 = before first wave)',ylabel='Cumulative budget fraction',ylim=(0,1.05))
        ax.legend(fontsize=7)
    fig.tight_layout();fig.savefig(output/'selected_allocations.png',dpi=160);plt.close(fig)
    # Descriptive means, explicitly not pooled confidence intervals.
    rows=[]
    for b in c['budgets']:
        labels={'Static CIB':'static_cib','Immediate':f'schedule_{b}',
                **{f'{f} winner':s for f,s in selection['budgets'][str(b)]['families'].items()}}
        for label,name in labels.items():
            value=raw[(raw.budget==b)&(raw.strategy==name)].infected.mean()
            rows.append(dict(budget=b,label=label,mean=value))
    fig,ax=plt.subplots(figsize=(8,4))
    for label,d in pd.DataFrame(rows).groupby('label'):ax.plot(d.budget,d['mean'],marker='o',label=label)
    ax.set(xlabel='Budget cap',ylabel='Mean final infections',title=f'{stage.capitalize()} results: descriptive means across conditions')
    ax.legend(fontsize=8);fig.tight_layout();fig.savefig(output/'performance.png',dpi=160);plt.close(fig)
    if stage=='tune':
        for b in c['budgets']:
            means=raw[raw.budget==b].groupby('strategy').infected.mean()
            aliases=pd.DataFrame(grid(c,b))
            aliases['mean_infected']=aliases.strategy.map(means)
            aliases.to_csv(output/f'parameter_grid_B{b}.csv',index=False)
            fig,axes=plt.subplots(2,3,figsize=(13,8))
            for ax in axes.ravel()[len(families(c)):]:ax.set_visible(False)
            for ax,family in zip(axes.ravel(),families(c)):
                data=aliases[aliases.family==family]
                if family=='uniform':
                    ax.plot(data.horizon,data.mean_infected,marker='o')
                    ax.set(xlabel='Duration',ylabel='Mean final infections')
                else:
                    table=data.pivot(index='horizon',columns='parameter',values='mean_infected')
                    im=ax.imshow(table,aspect='auto',cmap='YlOrRd')
                    ax.set(xticks=range(len(table.columns)),xticklabels=table.columns,
                           yticks=range(len(table.index)),yticklabels=table.index,
                           xlabel='Initial fraction' if family in ('initial_tail','two_pulse') else 'Slope / rate',ylabel='Duration')
                    fig.colorbar(im,ax=ax,label='Mean final infections')
                ax.set_title(family)
            fig.suptitle(f'Tuning grid: B={b}; descriptive means across conditions')
            fig.tight_layout();fig.savefig(output/f'parameter_search_B{b}.png',dpi=160);plt.close(fig)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output');report(p.parse_args().output)
