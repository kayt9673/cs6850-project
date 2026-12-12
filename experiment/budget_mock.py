"""Generate visibly labeled mock figures. No infection simulation is performed."""
import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from .budget_policy import allocation,grid,distinct_schedules


def family_comparison(output):
    """Shared-scale mock tuning view; identical integer schedules share values."""
    from matplotlib.colors import TwoSlopeNorm
    from matplotlib.patches import Rectangle
    output=Path(output)
    budget=6;static_mean=16.8;horizons=[3,6,10]
    ideal=np.pad(allocation(budget,'exponential',6,-1.),(0,4))
    rows=[]
    for family,parameters in [('uniform',[0.]),('linear',[-.8,-.4,.4,.8]),
                              ('exponential',[-2.,-1.,1.,2.]),
                              ('initial_tail',[.25,.5,.75]),('two_pulse',[.25,.5,.75]),('immediate',[0.])]:
        for h in ([1] if family=='immediate' else horizons):
            for parameter in parameters:
                counts=allocation(budget,family,h,parameter)
                padded=np.pad(counts,(0,10-len(counts)))
                mean=10.5+.75*float(np.abs(padded-ideal).sum())
                rows.append(dict(family=family,horizon=h,parameter=parameter,
                    allocation=json.dumps(counts),mean_infected=mean,
                    static_mean_infected=static_mean,delta_vs_static=mean-static_mean,
                    budget=budget,data_kind='MOCK'))
    data=pd.DataFrame(rows)
    data.to_csv(output/'mock_family_comparison.csv',index=False)
    bound=float(data.delta_vs_static.abs().max())
    norm=TwoSlopeNorm(vmin=-bound,vcenter=0.,vmax=bound)
    fig=plt.figure(figsize=(14,9))
    layout=fig.add_gridspec(2,3,
        left=.065,right=.87,bottom=.22,top=.85,wspace=.38,hspace=.65)
    titles=['Uniform','Linear','Exponential','Initial + gradual reserve','Two-batch','Immediate CIB (reference)']
    for column,(family,title) in enumerate(zip(['uniform','linear','exponential','initial_tail','two_pulse','immediate'],titles)):
        ax=fig.add_subplot(layout[column//3,column%3])
        frame=data[data.family==family]
        table=frame.pivot(index='horizon',columns='parameter',values='mean_infected')
        values=table.to_numpy()-static_mean
        im=ax.imshow(values,cmap='RdBu_r',norm=norm,aspect='auto')
        ax.set_title(title,fontsize=12,pad=12)
        ax.set_xticks(range(len(table.columns)))
        ax.set_xticklabels(['—'] if family in ('uniform','immediate') else [f'{x:g}' for x in table.columns])
        ax.set_yticks(range(len(table.index)))
        ax.set_yticklabels(['t = 0'] if family=='immediate' else table.index)
        if column%3==0:ax.set_ylabel('Allocation duration H (steps)')
        ax.set_xlabel({'uniform':'No shape parameter','linear':'Slope s','exponential':'Rate k','immediate':'All budget initially','initial_tail':'Initial fraction f','two_pulse':'Initial fraction f'}[family],fontsize=10)
        for i in range(len(table.index)):
            for j in range(len(table.columns)):
                color='white' if abs(values[i,j])/bound>.7 else '#202020'
                ax.text(j,i,f'{values[i,j]:+.1f}\n({table.iloc[i,j]:.1f})',ha='center',va='center',fontsize=10,color=color)
                if family!='immediate' and np.isclose(table.iloc[i,j],table.to_numpy().min()):
                    ax.add_patch(Rectangle((j-.47,i-.47),.94,.94,fill=False,edgecolor='#f2c300',linewidth=2.8))
        ax.tick_params(axis='both',length=0)
    cax=fig.add_axes([.91,.28,.016,.48])
    cb=fig.colorbar(im,cax=cax)
    cb.set_label('Mean infections minus static CIB',fontsize=10)
    fig.suptitle('MOCK TUNING COMPARISON ACROSS SCHEDULE FAMILIES — B = 6\n'
                 'Same outbreak conditions and shared color scale; static CIB mean = 16.8',fontsize=14,y=.97)
    fig.text(.5,.14,'Blue: fewer infections than static  •  Red: more  •  Gold outlines: family minima (including ties)',ha='center',fontsize=10)
    fig.text(.5,.095,'Cell: difference from static (absolute mean infections). Negative slope/rate puts more weight on early spending.',ha='center',fontsize=10)
    fig.text(.5,.025,'MOCK PREVIEW — invented tuning values; not experimental evidence',ha='center',fontsize=11,color='#a02424')
    for ext in ('png','pdf'):fig.savefig(output/f'mock_02b_family_comparison.{ext}',dpi=170)
    plt.close(fig)
    return data


def generate(output):
    output=Path(output);output.mkdir(parents=True,exist_ok=True)
    colors={'Static CIB':'#777777','Immediate CIB':'#202020','Uniform':'#e69f00','Linear front-loaded':'#009e73','Exponential front-loaded':'#0072b2','Initial + reserve':'#9467bd','Two-batch':'#d55e00'}
    schedules={'Immediate CIB':allocation(12,'immediate'),
        'Uniform':allocation(12,'uniform',6),
        'Linear front-loaded':allocation(12,'linear',6,-.8),
        'Exponential front-loaded':allocation(12,'exponential',6,-1.),
        'Initial + reserve':allocation(12,'initial_tail',6,.5),
        'Two-batch':allocation(12,'two_pulse',6,.5)}
    def save(fig,name):
        fig.text(.5,.015,'MOCK PREVIEW — invented performance; not experimental evidence',ha='center',fontsize=10,color='#a02424')
        fig.tight_layout(rect=(0,.06,1,.94))
        for ext in ('png','pdf'):fig.savefig(output/f'{name}.{ext}',dpi=170)
        plt.close(fig)
    fig,axes=plt.subplots(1,2,figsize=(12,4.5))
    for i,(label,counts) in enumerate(schedules.items()):
        y=np.pad(counts,(0,6-len(counts)))
        axes[0].plot(range(6),y,marker='o',label=label,color=colors[label])
        # Step at t=0 explicitly separates immediate from pre-outbreak static.
        axes[1].step([-1,*range(6),6],[0,*np.cumsum(y)/12,1],where='post',label=label,color=colors[label])
    axes[1].plot([-1,6],[1,1],linestyle='--',color=colors['Static CIB'],label='Static CIB: before seed known')
    axes[0].set(xlabel='Decision step: 0 is before transmission wave 1',ylabel='Nodes scheduled for immunization',xticks=range(6))
    axes[1].set(xlabel='Decision step (-1 = pre-outbreak)',ylabel='Cumulative fraction of budget',ylim=(-.03,1.08))
    axes[1].legend(fontsize=8,loc='lower right');fig.suptitle('ALLOCATION PREVIEW: B = 12, six-step examples\nScheduled spending; actual spending stops if the outbreak ends')
    save(fig,'mock_01_allocation_curves')
    rows=[]
    horizons=[3,6,10];rates=[-2.,-1.,1.,2.]
    ideal=np.pad(allocation(6,'exponential',6,-1.),(0,4))
    for h in horizons:
        for k in rates:
            counts=allocation(6,'exponential',h,k);padded=np.pad(counts,(0,10-len(counts)))
            value=10.5+.75*float(np.abs(padded-ideal).sum())
            rows.append(dict(horizon=h,rate=k,mean_infected=value,allocation=json.dumps(counts),data_kind='MOCK'))
    frame=pd.DataFrame(rows);frame.to_csv(output/'mock_tuning_grid.csv',index=False)
    matrix=frame.pivot(index='horizon',columns='rate',values='mean_infected')
    fig,ax=plt.subplots(figsize=(8,4.5));im=ax.imshow(matrix,aspect='auto',cmap='YlOrRd')
    ax.set(xticks=range(4),xticklabels=rates,yticks=range(3),yticklabels=horizons,
           xlabel='Exponential rate: negative = earlier spending; positive = later',ylabel='Allocation duration (steps)')
    for i in range(3):
        for j in range(4):ax.text(j,i,f'{matrix.iloc[i,j]:.1f}',ha='center',va='center')
    fig.colorbar(im,ax=ax,label='Mock mean final infections');fig.suptitle('MOCK TUNING: exponential schedules at B = 6\nExample selection: rate −1, duration 6; actual winner is unknown')
    save(fig,'mock_02_parameter_search')
    family_comparison(output)
    rows=[dict(strategy=s,mean_infected=i,mean_immunized=m,data_kind='MOCK') for s,i,m in [
        ('Static CIB',16.8,6.),('Immediate CIB',12.8,6.),('Uniform',14.1,4.2),
        ('Linear front-loaded',12.,4.8),('Exponential front-loaded',11.3,5.1),('Initial + reserve',11.6,5.4),('Two-batch',13.1,4.7)]]
    data=pd.DataFrame(rows);data.to_csv(output/'mock_confirmation.csv',index=False)
    fig,axes=plt.subplots(1,2,figsize=(13,5.8))
    for ax,col,label in [(axes[0],'mean_infected','Mean final infections (lower is better)'),(axes[1],'mean_immunized','Mean immunizations actually used')]:
        ax.barh(data.strategy,data[col],color=[colors[x] for x in data.strategy]);ax.invert_yaxis();ax.set_xlabel(label)
        for i,v in enumerate(data[col]):ax.text(v+.1,i,f'{v:.1f}',va='center',fontsize=9)
        ax.set_xlim(0,data[col].max()*1.18)
    axes[1].axvline(6,color='black',linestyle='--',linewidth=.8)
    fig.suptitle('MOCK CONFIRMATION: B = 6, new paired outbreak trials\nFamily winners are frozen from tuning; no real confidence intervals shown')
    save(fig,'mock_03_confirmation')
    (output/'MOCK_DATA_NOTICE.txt').write_text('All performance values in this folder are invented for layout review. Allocation quotas are computed by the proposed schedule formulas. No outbreak experiment produced these performance values.\n')
    return output


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',default='analysis/schedule_preview');generate(p.parse_args().output)
