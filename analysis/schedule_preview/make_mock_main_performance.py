"""Standalone mock of held-out performance by allowed budget; no simulation."""
from pathlib import Path
import csv
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

out=Path(__file__).resolve().parent
budgets=[2,4,6,9,12]
series={
    'Uniform family winner':([25.0,19.0,14.1,7.5,4.0],'#e69f00','-'),
    'Linear family winner':([23.0,16.5,12.0,5.0,2.0],'#009e73','-'),
    'Exponential family winner':([22.0,15.8,11.3,4.3,1.8],'#0072b2','-'),
    'Initial + reserve family winner':([22.5,16.0,11.6,4.5,1.5],'#9467bd','-'),
    'Two-batch family winner':([24.0,18.5,13.1,6.5,3.0],'#d55e00','-'),
    'Static CIB':([26.0,21.0,16.8,12.3,9.0],'#777777','--'),
    'Immediate CIB':([24.0,18.0,12.8,4.0,1.0],'#202020','--'),
}
with (out/'mock_main_performance.csv').open('w',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=['budget_cap','strategy','mean_infected','data_kind'])
    writer.writeheader()
    for label,(values,_,_) in series.items():
        for budget,value in zip(budgets,values):
            writer.writerow(dict(budget_cap=budget,strategy=label,mean_infected=value,data_kind='MOCK'))
fig,ax=plt.subplots(figsize=(10,6.2))
for label,(values,color,style) in series.items():
    ax.plot(budgets,values,color=color,linestyle=style,marker='o',linewidth=2,label=label)
ax.set(xlabel='Total budget allowed (nodes)',ylabel='Mean final infected nodes on confirmation trials',
       xticks=budgets,ylim=(0,28))
ax.grid(axis='y',alpha=.2)
ax.legend(fontsize=8)
fig.suptitle('MOCK MAIN RESULT: performance across budget conditions\nFamily parameters selected on tuning trials; outcomes measured on fresh trials',fontsize=13)
fig.text(.5,.075,'Each family can have different selected parameters at each budget. Lines connect tested budget conditions.',ha='center',fontsize=9)
fig.text(.5,.025,'MOCK DATA — invented values, not experimental evidence; no confidence intervals shown',ha='center',fontsize=10,color='#a02424')
fig.tight_layout(rect=(0,.12,1,.91))
for ext in ('png','pdf'):fig.savefig(out/f'mock_04_main_performance.{ext}',dpi=170)
plt.close(fig)
