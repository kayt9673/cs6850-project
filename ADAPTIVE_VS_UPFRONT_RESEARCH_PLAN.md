# Adaptive versus immediate immunization

## Research question

**Under what transmission conditions and immunization budgets does adapting to
an unfolding outbreak prevent more infections than spending the entire budget
immediately?**

The central tradeoff is early protection versus better information about where
infection actually spreads. The primary goal is to identify the conditions under
which dynamic selection becomes beneficial. Optimizing the fraction of budget
spent initially versus reserved for later is a possible subsequent extension.

This plan belongs to the `adaptive-vs-upfront` branch, created directly from
`main`. The experiment is implemented; the full research run and its results are
pending. See [the runner guide](ADAPTIVE_UPFRONT_RUNNER.md) for commands, resume
behavior, and output interpretation.
The earlier sustained-spread experiment remains on `sustained-dynamic-followup`.
The MIG adaptation, exact CIB shortcut, and compact checkpoint support have been
brought over selectively, with a separate runner for this design.

## Motivation

Our previous experiments suggested that spending the budget before propagation
can prevent infections that gradual intervention cannot reverse. They also
showed that deeper outbreaks alone did not give dynamic CIB a consistent
advantage over dynamic MIG.

Those findings motivate a different question: when does the information gained
by observing an outbreak justify delaying protection? A negative result is also
informative: immediate allocation may be preferable over the tested conditions.

The previous static strategy planned before knowing the initial infection and
could immunize the would-be seed. This new design compares two responses to the
same detected infection, giving both strategies the same starting information.

## Shared model and starting information

Use the existing activity-dependent independent cascade model on an undirected
graph, with directed transmission opportunities having probability

\[
p_{uv}=\beta a_u a_v.
\]

Start with one uniformly selected infected node. Both strategies know its
identity, the graph, node activities, and transmission probabilities. Neither
strategy knows which future transmissions will succeed.

Intervention begins before the first transmission wave. Infected nodes cannot
be immunized. Immunization prevents infection permanently. Each newly infected
node gets one opportunity to transmit to each susceptible neighbor.

The immediate policy can spend all of its budget at the initial state. The
adaptive policy is deliberately restricted to one immunization before each wave,
up to the same total cap. This compares two deployment policies, rather than an
unrestricted adaptive optimizer that could choose immediate spending itself.

Simulation time is measured in transmission waves. Planning computation does
not allow infections to advance during a decision; computation time is reported
separately. Real-world computational delays are outside the initial model.

## Strategies

| Strategy | Allocation rule | Role |
| --- | --- | --- |
| Immediate CIB | Select all B susceptible nodes at the initial infection state, greedily recalculating marginal CIB after each selection. No transmission occurs between selections. | Principal immediate comparator |
| Adaptive CIB | Select one susceptible node before each wave, updating CIB using the current infection state and remaining budget. | Principal adaptive method |
| Adaptive MIG | Select at most one node per wave using the existing budget-constrained MIG adaptation. | Local adaptive comparator |
| Immediate AR | Select B susceptible nodes by AR at the initial state. | Simple immediate reference |

The principal contrast is **adaptive CIB versus immediate CIB**. An adaptive
method beating immediate AR alone would not establish an advantage from
adaptation: the ranking rule also differs.

For immediate CIB, score the benefit of blocking each candidate conditional on
the known seed and already selected immunizations. Recompute benefits as the
blocked set grows. This requires a planner conditioned on the initial infection
state; the earlier static planner, which samples unknown outbreak seeds, is not
the appropriate baseline.

Retain the existing definition of CIB: each marginal benefit assumes no further
immunizations beyond the current blocked set plus the candidate. Its use in
repeated dynamic decisions remains a heuristic, so conclusions concern these
implemented policies rather than globally optimal adaptive intervention.

MIG retains its frontier-neighbor eligibility and positive-score stopping rule.
CIB considers all susceptible candidates. Any interpretation involving MIG must
acknowledge these differences as well as its local scoring horizon.

## Initial experiment grid

Start on the existing football network, with 115 nodes and 613 edges.

| Parameter | Proposed values |
| --- | --- |
| Total immunization budget B | 1, 2, 4, 6, 9, 12 nodes |
| Transmission parameter beta | 0.3, 0.5, 0.7, 0.9 |
| Activity distributions | Exponential, power law, negative binomial |
| Activity realizations | Three independently seeded realizations per distribution |
| Activity floor | 0.45 for the initial study, preserving the sustained-spread regime |
| Initial infection | One uniformly selected node, known to every policy |
| Outbreak trials | 50 per activity realization and beta |
| CIB samples | Initially 300 per decision, with a small ranking-stability check |
| Adaptive intervention rate | One node per transmission wave |

This gives **1,800 unique outbreak scenarios**, each evaluated at six budgets
with four policies: **43,200 policy evaluations**. The completed timing pilot
estimates about **5.5 hours of active computation**, targeting roughly six hours.
Immediate CIB must plan an entire set per outbreak, so stronger transmission
settings remain substantially more expensive.

The trial count was reduced from 200 to 50 to meet the runtime target. The
original design is preserved in `configs/adaptive_upfront_200_trials.json`.
All parameter settings and activity realizations are retained, along with the
300-sample CIB calculation. This preserves the research question and comparison
rules while increasing conditional sampling uncertainty by approximately a
factor of two. Confirm promising crossover regions with fresh trials; small
differences may remain inconclusive in the smaller run.

The 0.45 floor previously placed about 90% of activities at the floor. Retaining
it provides continuity with the sustained-spread experiment, but limits claims
about heterogeneous activity regimes. A later sensitivity analysis should vary
the activity construction without selecting settings based on which policy wins.

### Pairing and replication

For a given activity realization, beta, and trial, reuse the initial infected
node and live-edge scenario across every policy and budget. Keep planning
randomness independent of the evaluation future. Policies receive only the
infection observations available at their decision time.

Use the same activity realizations across beta and budget settings. Retain all
outbreaks, including those that end immediately. Repeated methods and budgets
are paired evaluations of a scenario, not additional independent outbreaks.

## Two boundary cases that make the design interpretable

### One-node budget

With B = 1, immediate CIB and adaptive CIB both make their only decision at the
same initial state. With the same planner and planning randomness, their chosen
node and infection outcome should match. This is an implementation check.

### Budget sufficient to surround the seed

Every football node has between 7 and 12 neighbors. If B is at least the initial
seed's degree, an immediate policy can immunize every neighbor and prevent all
further infections. With B = 12, this is possible for every seed in this graph.

Include an explicit immediate containment check: immunize the seed's neighbors
when the budget permits. Final infections must then equal one, which adaptive
intervention cannot improve upon. This is a known feasible solution; do not
assume that a noisy greedy CIB implementation always discovers it. Report any
failure of immediate CIB to attain this benchmark separately.

The intermediate budgets are the primary opportunity for a meaningful crossover.
At B = 9, report whether complete seed containment was feasible in each trial,
because feasibility varies with the initial node's degree.

## Outcomes and crossover analysis

The primary outcome is final infected percentage, measured against all network
nodes, including the initial seed. Define

\[
D(\beta,B)=\mathbb{E}\left[
100\frac{|I_{\mathrm{adaptive}}|}{|V|}
-100\frac{|I_{\mathrm{immediate}}|}{|V|}
\right].

The units are **percentage points**:

- D < 0 favors adaptive selection.
- D > 0 favors immediate spending.
- Values near zero with substantial uncertainty are inconclusive.

Compute paired differences within each activity realization and parameter
setting. Show the realizations separately before presenting pooled descriptive
means. Any pooled uncertainty calculation must preserve the pairing and account
for shared activity realizations, rather than treating every output row as
independent. Three activity realizations provide limited evidence about
variation between activity assignments.

The main figure is a heatmap of D across beta and budget. Also show curves of
final infected percentage versus budget for each policy. Report paired
uncertainty, win/tie/loss frequencies, actual immunizations, and computation time.
Do not assume there is a single monotonic threshold. The result may be several
regions, no clear crossover, or immediate dominance throughout the tested grid.
Confirm any apparent crossover using fresh trials, rather than declaring a
threshold from one noisy cell among many comparisons.

Record untreated size and depth for secondary analysis. Define depth subgroups
using the shared untreated scenario, not the policy's resulting outbreak, so
the same cases are compared across policies. Budget saved by an adaptive policy
is a secondary benefit; it does not count as an improvement in the primary
infection outcome. Do not force unnecessary vaccinations after an outbreak ends
merely to equalize realized spending.

## Hypothesis and possible explanations

**Proposed hypothesis:** Adaptive intervention is most useful when resources
are scarce and early transmission reveals which competing routes require
protection. Immediate intervention is favored when the cost of early infections
is large or the budget can contain the initial infection.

At low transmission, many outbreaks may end before adaptation has much value.
At high transmission, waiting may permit rapid spread that cannot be reversed.
Intermediate regimes could allow useful learning before too much damage occurs.
These are hypotheses to test, not assumed outcomes. Long outbreaks alone do not
guarantee an adaptive advantage; the observations must change useful choices.

## Diagnostic controls and extensions

### Distinguish the cost of waiting from the benefit of revising choices

Add a delayed precomputed policy on a smaller diagnostic subset. At the initial
state, compute an ordered B-node CIB plan. Attempt to immunize its next planned
node before each wave, without replanning. If that target is already infected,
skip it, do not replace it, and advance to the next planned position on the next
wave. This deliberately measures the consequences of delaying a fixed plan;
wasted opportunities must be reported.

Compare immediate deployment of that exact set with its delayed deployment to
measure the cost of waiting under a fixed plan. Compare delayed deployment with
adaptive CIB to assess the benefit of revising allocations, including avoiding
targets that are no longer eligible. These contrasts are diagnostic; they are
not a unique additive decomposition of all effects of adaptation.

### Test sensitivity to the intervention rate

The primary adaptive policy uses one node per wave. On selected settings, allow
two or four nodes per wave to check whether the result depends strongly on that
rate. An observed disadvantage of the one-node policy does not establish that
all adaptive schedules are inferior.

### Add a setting with informative branching

If football offers little adaptive advantage, test a predeclared family of small
community networks where several routes lead from the initial infected region
to different parts of the graph. Observing which route becomes active could
make reserving budget useful. Include several graph realizations and enough
local connectivity to avoid a trivially affordable seed cut.

Choose topology and transmission settings from their structure and untreated
spread diagnostics, not from which policy wins. A constructed example can
illustrate a mechanism, but broad claims require more than one favorable graph.

### Explore partial immediate spending later

If the first study identifies an adaptive advantage or a clear dependence on
conditions, vary the fraction of B spent immediately and reserve the rest for
later decisions. This addresses the related allocation question of how much to
commit initially. Keep it separate from the primary comparison so the initial
study remains straightforward.

## Implementation priorities

1. Bring over the verified MIG adaptation, deterministic evaluation streams,
   progress reporting, and compact pause/resume mechanics needed for this study.
2. Implement immediate planning conditioned on a known initial infection.
3. Verify the B = 1 identity and feasible-neighborhood containment checks.
4. Save infected percentage, actual immunizations, untreated depth, seed identity,
   containment feasibility, and activity/planning/evaluation seeds.
5. Benchmark small runs spanning low and high beta and budget, then finalize the
   run size before launching the full experiment.
6. Analyze the paired crossover map and confirm any promising regions on fresh
   scenarios before extending the study.

The intended contribution is practical: determine when it is better to commit
immunization resources immediately and when observing the outbreak makes delayed,
adaptive allocation worthwhile under a common model and budget.
