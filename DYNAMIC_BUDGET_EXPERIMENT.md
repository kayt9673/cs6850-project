# CIB budget allocation: experiment workflow and mock outputs

> **Design proposal with runnable support scripts. All performance values in the
> preview figures and example results below are MOCK DATA.** They illustrate the
> intended output, not findings from an experiment. Allocation curves are computed
> from the actual proposed schedule formulas. The full tuning and confirmation
> experiments have not been run.

## Research question

**With the same total immunization budget, which spending schedule gives dynamic
CIB the lowest expected final infection count, and how does it compare with
pre-outbreak static CIB?**

Keep the original static comparison for continuity with the exploratory paper.
Also include immediate CIB as a scheduling strategy similar to static: it spends
all budget after observing the initial infection but before the first transmission.
This extra comparator helps distinguish the value of observing the seed from the
value of spreading interventions over time.

The experiment searches a predefined set of schedules. The result will be the
**best tested schedule**, not a proof of a globally optimal allocation policy.
The previous next-wave-risk threshold rule and MIG comparison are replaced by
this CIB-only study.

## What stays fixed, and what changes

Every method has the same graph, activities, transmission probabilities, and
total budget cap B. The propagation model remains independent cascade with
`p_uv = beta * a_u * a_v`. All candidate methods use CIB to select nodes.

| Strategy | Information used | When it spends |
| --- | --- | --- |
| Literal static CIB | Graph, activities, probabilities, and a distribution over possible initial seeds; does not know the realized seed | Selects B nodes before the outbreak begins |
| Immediate CIB | Knows the realized initial infected node | Selects B susceptible nodes before the first transmission wave |
| Uniform scheduled CIB | Current observed infection state at each decision | Equal planned spending over a chosen number of steps, subject to integer rounding |
| Linear scheduled CIB | Current observed infection state | Planned spending increases or decreases linearly over time |
| Exponential scheduled CIB | Current observed infection state | Planned spending increases or decreases exponentially over time |
| Initial batch + gradual reserve CIB | Current observed infection state | Spend a chosen fraction initially, then distribute the reserve evenly over later steps |
| Two-batch CIB | Current observed infection state | Spend a chosen fraction initially and release the entire reserve at one later decision |

Static can protect the would-be initial seed, yielding zero infections. Dynamic
strategies start with one infected node and cannot reverse that infection. This
is a real difference between preventive and responsive immunization; report it
when interpreting static comparisons. The immediate-versus-scheduled comparison
holds starting information fixed.

A scheduled strategy has a predetermined spending curve, but its **node choices
remain dynamic**. Before each wave, recompute CIB using the observed infection
state. If several nodes are scheduled, select greedily and update CIB after each
selection without advancing infection between them. Future realized live edges
are never passed to the planner.

If the outbreak ends before the schedule finishes, stop intervening and report
unused budget. Do not immunize after the outbreak just to equalize expenditure.
There are no additional interventions after the last scheduled step. If too few
susceptible nodes remain, use only the feasible quota. All outbreak trials are
retained, including those with no spread.

## Schedule families and parameters

Let `t = 0,...,H-1` index decision opportunities. **t=0 is before transmission
wave 1**, after the initial infection is known. H is the allocation duration, not
the realized outbreak length. For H>1, set `x_t = 2t/(H-1)-1`.

| Family | Unnormalized spending weights | Parameters searched |
| --- | --- | --- |
| Immediate | All budget at t=0 | None |
| Uniform | `w_t = 1` | H = 3, 6, 10 |
| Linear | `w_t = 1 + s*x_t` | H = 3, 6, 10; s = −0.8, −0.4, 0.4, 0.8 |
| Exponential | `w_t = exp(k*x_t)` | H = 3, 6, 10; k = −2, −1, 1, 2 |
| Initial batch + gradual reserve (`initial_tail`) | `w_0 = f`; `w_t = (1-f)/(H-1)` for t>0 | H = 3, 6, 10; f = 0.25, 0.50, 0.75 |
| Two-batch (`two_pulse`) | `w_0 = f`; `w_(H-1) = 1-f`; zero otherwise | H = 3, 6, 10; f = 0.25, 0.50, 0.75 |

Negative s or k puts more weight on early spending; positive values reserve more
for later. Zero slope/rate equals uniform and is not redundantly searched.

The two new families test an explicit initial-response/reserve tradeoff. The
first uses the reserve gradually as infection locations become observable; the
second saves it for one later intervention. For two-batch, H=6 means the second
batch is at t=5, immediately before transmission wave 6. Both are fixed spending
schedules with dynamic CIB node choices, not infection-triggered release rules.

Convert weights into integer quotas by cumulative rounding:

\[
C_t=\left\lfloor B\frac{\sum_{j=0}^{t}w_j}{\sum_{j=0}^{H-1}w_j}\right\rfloor,
\qquad b_t=C_t-C_{t-1},\quad C_{-1}=0.
\]

Set the last cumulative quota exactly to B to avoid floating-point error.
Consequently every planned schedule totals B. Small budgets can yield identical
integer schedules from different parameter combinations. Evaluate each distinct
schedule once and retain all its family/parameter aliases. This avoids treating
identical policies as independent competitors. The initial fraction is a target
before rounding: for example, B=2 and f=0.25 allocates zero nodes initially.
Report the actual integer quota sequence alongside the nominal parameters.

There are **46 parameter combinations per budget**, including immediate. After
integer rounding, there are **19, 38, 40, 44, and 46 distinct dynamic schedules**
at **B=2, 4, 6, 9, and 12**, respectively. Static is an additional baseline at
each budget.

## Budget conditions versus schedule decisions

**We run the experiment across five total budget caps: B=2, 4, 6, 9, and 12 nodes.**
Budget is an experimental condition representing the resources available, not a
schedule parameter optimized by a method. At each budget, every competing
strategy—including static and immediate CIB—receives that same cap.

| Quantity | Role | How it is handled |
| --- | --- | --- |
| Total budget B | Experimental condition | Repeat the search and confirmation at B=2, 4, 6, 9, and 12 |
| Duration H | Schedule decision | Tune separately for each family and budget |
| Linear slope s / exponential rate k / initial fraction f | Schedule decision | Tune within the relevant family at each budget |
| Actual immunizations used | Measured outcome | Report it; it can be below B if an outbreak ends early |

For example, fix B=6, search each family's durations and shape parameters, freeze the
family winners, and evaluate them on fresh trials. Repeat the same process at
B=2, 4, 9, and 12. The best parameters may differ across budgets. We do not select a
winning budget: the question is how best to allocate each given resource cap.

## Shorter replication plan

To target roughly ten hours per computer, the current defaults reduce tuning
from **50 to 15** outbreaks and confirmation from **200 to 60** outbreaks per
activity realization/beta. Every schedule family, parameter combination, budget,
activity realization and transmission condition remains included. CIB still uses
**300 Monte Carlo samples**; five static plans remain in each setting.

The tradeoff is noisier schedule selection and less precise confirmation, not
reduced search coverage or a different node-ranking algorithm. For independent
outbreak comparisons, standard errors may be about 1.83 times larger than under
200 confirmation trials, assuming similar variance. Static comparisons still
have five planning replicates and should be interpreted at that level.
See the [distributed-run guide](DYNAMIC_BUDGET_DISTRIBUTED.md#runtime-target-and-research-tradeoff)
for the timing assumptions and instructions for replacing old configurations.

## Proposed experiment workflow

### 1. Establish the outbreak regime and comparison units

Use the football graph (115 nodes, 613 edges), activity floor **0.45**, beta **0.5
and 0.7**, three activity distributions, and three activity realizations per
distribution. This preserves the sustained-spread regime used in the completed
follow-up. Its earlier run had 51.4% of untreated scenarios reach four waves and
30.6% reach ten; those are historical observations, not promised values for the
new seed. The new run saves untreated depths for its own check.

Use **B = 2, 4, 6, 9, 12**, one uniformly sampled initial infection, and 300 Monte
Carlo samples per CIB decision. Adding 4 and 9 gives intermediate resource levels
for comparing how the preferred allocation changes with the cap. Budget 12 is an informative boundary: protecting all
neighbors of the known football seed is feasible, so immediate response can in
principle prevent every secondary infection. A noisy greedy method need not
always find that set. We should not expect delayed schedules to beat the
one-infection lower bound when immediate achieves it.

For each activity realization, beta, and trial, share the initial seed and
realized transmission scenario across all budgets and strategies. The static
plan never receives that realized seed. Activity realizations are held fixed
across beta, budget, and the two evaluation stages.

### 2. Tune every schedule family

Run **15 paired outbreaks per activity realization and beta** for every distinct
schedule at each budget. This is 270 unique tuning scenarios and **51,840 method
evaluations**, including static.

Static uses five independently seeded plans per activity realization/beta/budget;
each plan is reused on three tuning trials. Immediate and scheduled CIB plan for
each observed outbreak. This retains the original five-plan static design.

Plot performance across the parameter grid for each family. Keep activity
realizations and betas visible in the analysis, alongside descriptive averages.
The primary tuning criterion is **mean final infected nodes**, equally weighted
across the configured activity distributions, realizations, and betas.

### 3. Freeze the choices before confirmation

Choose **one winner per family per budget**, then choose **one overall winner per
budget** from all dynamic candidates, including immediate. Static is the baseline,
not an allocation candidate. The overall winner may be immediate.

One chosen curve per budget is used across both betas and all activity conditions;
we are not selecting separately after seeing each outbreak. Ties prefer immediate
when eligible, otherwise the deterministic schedule identifier. Duplicate family
winners are evaluated only once.

Write these choices to `selection.json`, together with the tuning-data hash.
They cannot change in response to confirmation outcomes. The selection script
uses only tuning data; confirmation verifies the frozen file against those data.

### 4. Confirm on fresh outbreak trials

Evaluate static, immediate, and the five selected family winners on **60 new
paired outbreaks per realization and beta**. The overall winner is already one
of these candidates, so it requires no additional evaluation.

This is 1,080 unique confirmation scenarios and **at most 37,800 evaluations**
across budgets, fewer when family winners are identical. Use new evaluation and
planning RNG streams, including five new static plans per setting. Each static
plan serves 12 confirmation trials. Activities remain the same, so the test
assesses new outbreaks under those activity realizations; it does not establish
generalization to unseen networks or activity assignments.

Fresh trials address selection optimism: a candidate can win a large grid partly
through random variation. Report the frozen winner even if it loses on the fresh
trials. Family-winner comparisons are secondary; do not silently select a new
primary winner from confirmation results.

### 5. Report outcomes and allocation behavior together

Primary outcomes are paired infection differences between the frozen overall
winner and (a) static CIB and (b) immediate CIB. Also report all five family
winners, actual immunizations used, unused budget, initial spending, untreated
depth strata, and computation time.

The **main performance figure is a line plot across budget conditions**: total
budget allowed on the horizontal axis, confirmation mean final infections on the
vertical axis, and five colored lines for the uniform, linear, exponential,
initial-batch-plus-reserve, and two-batch family winners. Static and immediate CIB appear as reference lines. Each point
shows the fresh-trial outcome of the best tuning-selected parameter combination
for that family at that budget. It is **not** the lowest confirmation outcome,
the best individual outbreak, or an average over every parameter combination.
The frozen overall winner per budget remains the primary comparison; showing
all five families makes that choice and its alternatives visible.

Use allocation curves to explain the selected strategies, and heatmaps as
supporting figures showing the full tuning grid. This keeps both schedule
parameters in the research design without crowding the main results plot.

Dynamic-versus-dynamic intervals use paired outbreak differences within each
fixed activity realization/beta/budget. Comparisons with static use paired
plan-level mean differences because static plans are reused. Five plans provide
limited precision. Plots pooling activity conditions are descriptive, not a
claim that all repeated rows are independent. Secondary parameter/family
comparisons have no automatic multiple-testing correction.

Possible findings include a benefit from reserving some budget, immediate
spending being best, or similar infection outcomes with less actual spending.
None is assumed in advance. The key research product is an allocation curve,
its parameter settings, and evidence about where it helps or fails.

## Sample output 1: allocation curves

![Preview of planned allocation curves](analysis/schedule_preview/mock_01_allocation_curves.png)

These examples use **B=12** and six-step schedules. The left panel shows nodes
scheduled per decision; the right shows cumulative spending. Literal static
spends before the seed is known, marked at t=−1. Immediate spends at t=0. Actual
spending curves can stop below the planned total when an outbreak ends.

These are examples from the grid, not schedules selected by a real experiment.
The line shape shows what “plot the budget allocation strategy” could mean.

## Sample output 2: parameter-search performance

![Mock tuning performance heatmap](analysis/schedule_preview/mock_02_parameter_search.png)

**All numbers are invented.** This example uses B=6 and shows one family's mean
infection count across duration and exponential rate. An analogous figure would
show the linear, initial-batch-plus-reserve, and two-batch families, with a small
curve for uniform duration. Here the mock
minimum is H=6, k=−1. A real analysis could instead select another rate or immediate.
Equivalent integer allocations must receive the same outcome even if their
parameter labels differ.

### Compare parameters and schedule families in one figure

![Mock shared-scale comparison across schedule families](analysis/schedule_preview/mock_02b_family_comparison.png)

Use **five family heatmap panels with one shared color scale**, plus an immediate
CIB reference panel in a two-by-three layout. The vertical axis is allocation
duration H throughout. The horizontal axis is slope for linear, rate for
exponential, and initial fraction f for the two reserve families; uniform has
one column because it has no shape parameter.

This example holds **B=6** and the evaluation conditions fixed across panels.
The color and first number in each cell show:

\[
\text{mean infections under schedule}-\text{mean infections under static CIB}.
\]

- **Blue / negative:** fewer infections than static CIB.
- **White / near zero:** a similar mean; this is not an equivalence test.
- **Red / positive:** more infections than static CIB.
- **Numbers in parentheses:** absolute mean final infections.
- **Gold outlines:** the best cells within each family, including ties.

**Every performance value is invented.** For example, the exponential cell at
H=6, k=−1 shows **−6.3 (10.5)**: its mock mean of 10.5 infections is 6.3 below
the mock static mean of 16.8. This demonstrates how to compare different parameter
combinations and families without switching color scales. The exponential values
match the preceding single-family tuning example. The separate mock confirmation
figure below illustrates a different set of trials, so its values need not match.

The panels have separate horizontal scales intentionally: a linear slope and an
exponential rate with the same numeric value are not equivalent schedules. Exact
duplicate integer allocations have identical mock outcomes. A yellow outline is
a descriptive tuning minimum, not evidence of statistical significance.

For real results, repeat this figure for each budget and keep the same set of
paired tuning scenarios and aggregation weights across all panels. Produce
additional versions by beta or activity condition if needed. The full grid uses
**tuning data**; confirmation should compare only the frozen family and overall
winners with static and immediate CIB. The example is reproducible with
`python -m experiment.budget_mock`, with values saved in
`analysis/schedule_preview/mock_family_comparison.csv` and a PDF alongside the PNG.

## Main performance result: confirmation outcomes across budgets

![Mock main performance line plot across budget conditions](analysis/schedule_preview/mock_04_main_performance.png)

**All plotted performance values are invented.** The horizontal axis is the total
budget **allowed**, not actual expenditure and not time. The vertical axis is
mean final infections on fresh confirmation trials. The five colors correspond
to schedule families; dashed lines provide static and immediate references.

For example, the exponential point at B=6 means: choose the exponential duration
and rate with the lowest mean infection count on the B=6 tuning trials, freeze
those parameters, then plot their mean on the new B=6 confirmation trials. The
point is 11.3 only in this mock example. Its B=4 and B=9 neighbors may use
different tuned parameters. Connecting them summarizes performance across
resource conditions; it does not depict one fixed schedule or imply evaluations
at intermediate budgets.

A family that won tuning can lose to another family or immediate CIB in
confirmation. Keep its original frozen selection and report that outcome. In
this illustration, the exponential family beats immediate at B=2 and B=6, but
immediate is best at B=12. This is only one possible pattern. The B=6 values
match the mock single-budget figure below.

Real results should include paired comparisons and uncertainty appropriate to
outbreak trials and reused static plans, with variation across activity
realizations visible in supporting plots. These mock lines have no invented
confidence intervals. Display each selected parameter tuple and integer quota
sequence in a companion table so readers can reconstruct the strategies.

The separate actual-spending plot below addresses efficiency. A different
optional scatter plot could put actual immunizations on the horizontal axis,
but that would answer a different question from performance at a fixed cap.

The preview is reproducible with
`python analysis/schedule_preview/make_mock_main_performance.py`; its CSV and PDF
are alongside the PNG. It performs no outbreak simulations.

## Supporting performance result: one budget's outcomes and spending

![Mock confirmation outcomes and spending](analysis/schedule_preview/mock_03_confirmation.png)

**Illustrative values only, B=6:**

| Frozen strategy | Mock mean infections | Mock mean immunizations |
| --- | ---: | ---: |
| Static CIB | 16.8 | 6.0 |
| Immediate CIB | 12.8 | 6.0 |
| Uniform family winner | 14.1 | 4.2 |
| Linear family winner | 12.0 | 4.8 |
| Exponential family winner | 11.3 | 5.1 |
| Initial batch + gradual reserve family winner | 11.6 | 5.4 |
| Two-batch family winner | 13.1 | 4.7 |

If real data looked like this, they would suggest that an exponential schedule
preserved useful later intervention opportunities. They would also show that
uniform delay was worse than immediate spending. Real results might show the
opposite. Actual paired intervals and variation across realizations would be
needed to assess those conclusions; the mock figure intentionally contains no
invented confidence intervals.

The same real figure should be produced per budget, with additional panels or
supplementary figures per beta and activity condition. The mock figures are
separate from real output directories and carry visible MOCK labels.

## Scripts, outputs, and commands

For two computers, use the [family-split run and transfer instructions](DYNAMIC_BUDGET_DISTRIBUTED.md). Computer A runs linear/exponential; computer B runs uniform and the two reserve families. Each independently tunes and confirms its families; the merge script validates and deduplicates the shared baselines and schedules before generating the combined analysis.

The active `budget_policy.py`, `budget_experiment.py`, and `budget_reporting.py`
now implement this schedule study. `budget_mock.py` regenerates the previews.
The old risk-threshold scripts/configurations are archived under
`archive/dynamic_budget_risk_v1/`. Existing `output/dynamic-budget-*` results belong
to that older design and are retained, not combined with the new experiment.

From this worktree:

```bash
cd /Users/kyledu/Classes/2026/INFO6850/cs6850-dynamic-budget
source /Users/kyledu/Classes/2025/4782/dora-implementation/code/.venv/bin/activate

# Regenerate mock plots only; performs no outbreak simulations.
python -m experiment.budget_mock

# Real tuning stage (start only after reviewing this design).
python -m experiment.budget_experiment --config configs/dynamic_budget.json --stage tune --output output/schedule-tune

# Confirmation reads the frozen tuning selection.
python -m experiment.budget_experiment --config configs/dynamic_budget.json --stage confirm --selection output/schedule-tune/selection.json --output output/schedule-confirm
```

Ctrl+C pauses after the current evaluation; a second Ctrl+C abandons unfinished
work. Replace `--output` with `--resume` and retain the stage/selection arguments
to continue. Results are batched in `raw.csv`, with torn-tail recovery, manifest
checks, and a writer lock. There is no growing separate checkpoint log. Static
plans can be deterministically reconstructed on resume.

Each real stage produces raw paired outcomes, activity snapshots, a schedule-grid
alias file, per-setting means, paired comparison intervals, untreated scenarios,
and allocation/performance figures. Tuning additionally writes `selection.json`;
confirmation writes `frozen_choices.csv`. The raw CSV includes the prescribed
quota and actual spend per dynamic decision, and whether static protected the
initial seed.

Use `configs/dynamic_budget_validation.json` for a tiny functionality check;
its results do not answer the research question. The full grid retains 46
parameter combinations per budget. With 15 tuning and 60 confirmation trials,
the unsplit run has 51,840 tuning evaluations and at most 37,800 confirmation
evaluations. The two-computer split repeats some baseline/identical-schedule work;
its timing projections are **8.4–9.0 hours for A** and **10.0–10.5 hours for B** on
hardware comparable to the benchmark Mac. These are rough projections, not a
runtime guarantee; the [distributed guide](DYNAMIC_BUDGET_DISTRIBUTED.md) records
the assumptions and research tradeoff.
