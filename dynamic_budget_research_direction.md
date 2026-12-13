# Dynamic budget experiment: core plots and research direction

These results come from `output/schedule-combined/`. Values below are descriptive
means across the activity and transmission conditions, not claims of statistical
significance. Confirmation uses 60 fresh outbreaks in each of 18 conditions:
1,080 paired outbreaks per strategy and budget. Schedule parameters were selected
on tuning data and frozen before confirmation.

## 1. Main performance comparison

File: [confirm/performance.png](output/schedule-combined/confirm/performance.png).

**What to look for:** Which schedule produces fewer infections at each budget.
The horizontal axis is the total budget allowed, not actual expenditure. Each
family's line uses its tuning-selected parameters at each budget and reports
their outcomes on fresh confirmation outbreaks. Static and immediate CIB are
the reference strategies.

**Brief result:** Immediate CIB has the lowest mean infections at every tested
budget. At **B=6**, immediate averages **7.88** infections, exponential **8.80**,
and static **13.48**. Delaying expenditure did not improve the overall mean over
immediate response. At B=12, immediate reaches **1.01** mean infections, close to
the one-infected-seed lower bound for responsive strategies.

## 2. Selected allocation grid

Recommended file: [confirm/selected_allocations_grid.png](output/schedule-combined/confirm/selected_allocations_grid.png).
A PDF and the plotted CSV values are saved alongside it.

![Selected integer allocations](output/schedule-combined/confirm/selected_allocations_grid.png)

**What to look for:** How much the selected schedules spend immediately versus
reserve for later. Each number is the planned number of nodes allocated at that
decision step; a dot means zero. Color shows the fraction of that budget allocated
at the step, using one common scale. All panels use steps 0–5, which cover every
selected allocation. Later planned allocations are zero, although outbreaks can
continue. This is planned spending, not mean actual expenditure: interventions
stop when an outbreak ends.

**Brief result:** Selected schedules generally favor substantial early spending.
At **B=6**, exponential allocates **[5, 0, 1]**: five nodes immediately and one
before the third transmission wave. Linear allocates **[3, 2, 1]**, initial plus
gradual reserve allocates **[4, 1, 1]**, and two-batch allocates **[4, 0, 2]**.
These schedules update their CIB node choices using the observed infection state
whenever an intervention is scheduled.

**Why use a grid:** Small integer budgets produce abrupt steps and overlapping
cumulative curves. The original
[selected_allocations.png](output/schedule-combined/confirm/selected_allocations.png)
also hides immediate's allocation because it draws a single point without a
marker. The grid makes every strategy visible without implying smooth spending
curves. B=2 and B=4 each contain only four distinct selected allocations across
the six displayed strategies, including immediate. Identical rows explicitly
show when family names represent the same policy; they do not add independent
evidence. Keep this as a supporting figure, alongside the performance results.

Reproduce the replacement figure without rerunning simulations:

```bash
source ~/.venvs/ml/bin/activate
python analysis/schedule_results/plot_allocations.py --results output/schedule-combined
```

## 3. Parameter-search heatmaps

Files:

- [B=2](output/schedule-combined/tune/parameter_search_B2.png)
- [B=4](output/schedule-combined/tune/parameter_search_B4.png)
- [B=6](output/schedule-combined/tune/parameter_search_B6.png)
- [B=9](output/schedule-combined/tune/parameter_search_B9.png)
- [B=12](output/schedule-combined/tune/parameter_search_B12.png)

**What to look for:** Which durations and shape parameters work best within each
family. Uniform has a duration-only line plot; the other families have heatmaps.
These plots summarize **tuning**, not confirmation, outcomes.

**Brief result:** Shorter schedules and heavier initial spending generally
perform better. At **B=6**, exponential **H=3, k=-2** averages **7.66 tuning
infections**, versus **19.28** for **H=10, k=+2**. Negative exponential rates
emphasize earlier spending; positive rates reserve more for later. The selected
exponential schedule's confirmation mean is 8.80, not 7.66.

**Reading caution:** Each heatmap panel has its own color scale. Compare numerical
scales, not colors alone, when comparing families. The corresponding
`tune/parameter_grid_B*.csv` files contain exact values and parameter aliases.

## 4. Infections versus actual spending

The supporting comparison is now generated from the real confirmation data.
Each figure has two horizontal bar charts: mean final infections on the left and
mean immunizations actually used on the right. A dashed line marks the budget cap.

Files:

- [B=2](output/schedule-combined/confirm/infections_vs_spending_B2.png)
- [B=4](output/schedule-combined/confirm/infections_vs_spending_B4.png)
- [B=6](output/schedule-combined/confirm/infections_vs_spending_B6.png)
- [B=9](output/schedule-combined/confirm/infections_vs_spending_B9.png)
- [B=12](output/schedule-combined/confirm/infections_vs_spending_B12.png)

PDF versions are saved alongside each PNG. The plotted values are in
[infections_vs_spending.csv](output/schedule-combined/confirm/infections_vs_spending.csv),
and the condition-level results are in
[method_summary.csv](output/schedule-combined/confirm/method_summary.csv).

![Confirmation infections and actual spending at B=6](output/schedule-combined/confirm/infections_vs_spending_B6.png)

**What to look for:** Whether reserving budget saves immunizations at an
acceptable infection cost. Lower expenditure alone does not establish a better
strategy: the primary objective here is to minimize infections under a fixed cap.

**Brief result at B=6:**

| Strategy | Mean infections | Mean immunizations |
| --- | ---: | ---: |
| Static CIB | 13.48 | 6.00 |
| Immediate CIB | 7.88 | 6.00 |
| Uniform | 10.49 | 4.39 |
| Linear | 9.41 | 4.73 |
| Exponential | 8.80 | 5.39 |
| Initial + gradual reserve | 9.18 | 5.00 |
| Two-batch | 9.26 | 4.89 |

Scheduled strategies spend less on average than immediate CIB, but allow more
infections. For example, exponential uses about **0.61 fewer immunizations** while
allowing about **0.91 additional infections** on average. This suggests a resource-use
tradeoff, rather than an advantage under the primary infection-minimization objective.

Reproduce the supporting figures without rerunning simulations:

```bash
source ~/.venvs/ml/bin/activate
python analysis/schedule_results/plot_spending.py --results output/schedule-combined
```

## Research interpretation

The main performance plot shows whether an allocation helps; the allocation grid
explain how it spends. In this tested football-network regime, immediate CIB wins
the overall tuning selection at every budget and retains the lowest mean infections
on confirmation. Among delayed schedules, strong early spending generally performs
better than withholding resources for later waves. This is evidence about the tested
grid and conditions, not proof that immediate allocation is globally optimal.

If extending the research toward resource efficiency, explicitly define how saved
immunizations are valued relative to additional infections. That would be a distinct
objective, not a reinterpretation of the current fixed-cap infection objective.

Use [paired_summary.csv](output/schedule-combined/confirm/paired_summary.csv) and
condition-level results before making significance claims. Static comparisons use
five reused planning replicates per setting. Also, immediate CIB observes the seed
while pre-outbreak static CIB does not, so their comparison includes an information
difference as well as intervention timing.

The two runs used different software environments. All 18,900 shared evaluations
and activity snapshots matched exactly; the difference and its limitations are
recorded in [MERGE_NOTES.md](output/schedule-combined/MERGE_NOTES.md).
