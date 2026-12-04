# Sustained-spread follow-up: results and next diagnostics

## Purpose

The research extension asks whether estimating downstream cascading immunization
benefit (CIB) improves dynamic immunization over a local Modified Immunization
Gain (MIG) baseline. Earlier experiments contained mostly short outbreaks,
leaving limited opportunity for downstream reasoning to help. This follow-up
tested the methods under conditions that produce substantially more sustained
spread.

This document summarizes the completed run in [`output/3`](../../output/3/).
The diagnostic experiments below are proposals; they have not been run.

## Experiment design

- Football network: 115 nodes and 613 undirected edges.
- Same activity-dependent independent cascade model: `p_uv = beta * a_u * a_v`.
- Three synthetic activity distributions, each with three independently seeded
  activity realizations; activity floor increased to 0.45.
- Transmission parameters `beta = 0.5, 0.7`; budget caps of 5% and 10%, rounded
  to 6 and 12 nodes.
- One uniformly selected initial infection and at most one immunization before
  each transmission step.
- Dynamic AR, adapted MIG, and pure CIB, with 300 Monte Carlo samples per CIB
  decision. This run did not test static methods or AR–CIB mixtures.
- 200 outbreak trials per activity realization and beta: **3,600 unique
  scenarios and 21,600 method evaluations**.

Methods and budget caps share each scenario's initial infection and live-edge
future. Planning uses separate randomness and cannot see that future. All trials
are included, including outbreaks that end immediately. Budgets are maximums;
methods may stop before spending them.

## Results

### Outbreaks became substantially deeper

Of the 3,600 untreated scenarios:

- **76.5%** spread beyond the initial infected node.
- **1,852 (51.4%)** reached at least four transmission waves.
- **1,103 (30.6%)** reached at least ten waves.

For comparison, only 7.6% of scenarios in the preceding four-network follow-up
exceeded three waves. The new run therefore provides considerably more evidence
about sustained cascades, although it also changes the network mix and activity
regime. A wave is a successful transmission generation; the final empty step is
excluded. Without immunization, mean final infections were **23.58 nodes**.

### CIB improved on AR, but had no consistent advantage over MIG

The following means give equal weight to each activity realization, distribution,
beta, and budget setting:

| Dynamic method | Mean final infected nodes | Mean nodes immunized |
| --- | ---: | ---: |
| AR | 18.39 | 4.78 |
| Adapted MIG | **11.59** | 3.90 |
| Pure CIB | 11.73 | 3.92 |

CIB reduced infections by **36.2% relative to AR**. Its mean was lower than AR's
in every one of the 36 fixed settings: three distributions × three activity
realizations × two betas × two budgets.

Against MIG, CIB had a lower mean in **16 settings** and a higher mean in **20**.
Overall, CIB produced **0.14 more infections per evaluation, or 1.2% more than
MIG**, while using nearly the same number of immunizations. Results varied by
setting:

| Beta | Budget cap | AR mean infected | MIG mean infected | CIB mean infected |
| --- | ---: | ---: | ---: | ---: |
| 0.5 | 5% | 8.32 | 5.37 | **5.25** |
| 0.5 | 10% | 8.15 | **5.12** | 5.17 |
| 0.7 | 5% | 29.63 | **19.80** | 19.88 |
| 0.7 | 10% | 27.46 | **16.08** | 16.64 |

Within the **1,103 scenarios with at least ten untreated waves**, CIB averaged
**27.86 infections**, compared with **27.56 for MIG**, averaging over both budget
caps. These are 1,103 unique scenarios evaluated twice, not 2,206 independent
outbreaks.

The per-setting paired 95% intervals exclude zero in CIB's favor in three of the
36 MIG comparisons and in MIG's favor in four. The other 29 include zero. These
are exploratory intervals without multiple-testing correction, conditional on
each activity realization. They do not establish equivalence or quantify
uncertainty across networks.

### Interpretation for the research extension

The results support CIB over AR in this setting, but do not demonstrate a
consistent additional benefit over adapted MIG. Substantially deeper outbreaks
did not produce the anticipated average CIB advantage. This suggests that short
outbreaks alone are insufficient to explain the earlier findings.

Depth measures how far an outbreak travels, not whether downstream information
changes the best intervention. A local rule can stop a long cascade by blocking
an early transmission route. The data currently do not tell us whether MIG and
CIB usually agree on that route, or whether their different choices have similar
outcomes.

These conclusions apply to the tested football regime. They do not show that
downstream reasoning is useless in general, or establish which mechanism caused
the small CIB–MIG difference.

## Steps to identify the explanation

### 1. Compare decisions at the same infection state

**Question:** Does MIG already identify the choices that CIB considers valuable?

Start with a small, fixed replay subset, such as five trials in each of the 18
activity-realization/beta combinations: 90 unique scenarios, at both budgets.
Choose it before examining which method won. Use saved activity snapshots and
evaluation seeds to reproduce the original outbreaks with the saved code version.

Add compact decision logging: infected/frontier sets, immunized nodes, remaining
budget, selected node or no action, eligible candidate counts, top scores, and
ties. On each visited state, ask **both rules** what they would choose without
letting the diagnostic query alter the original planning RNG stream. Probe states
visited by both policies, and label which policy generated each state.

Compare the first decision, same-state agreement, candidate overlap, and whether
CIB selects nodes outside the current frontier's susceptible neighbors. Do not
compare the two policies' “step 3” decisions as if they saw the same state: earlier
choices can make their infection histories diverge.

Frequent same-state agreement would support the explanation that MIG captures
much of the actionable information already. Frequent disagreement with similar
final outcomes would motivate the remaining diagnostics. These choices cannot
be recovered directly from the existing outcome CSV; instrumented replays are
needed.

### 2. Check whether 300 samples give stable CIB rankings

**Question:** Is Monte Carlo noise masking a useful downstream signal?

Select a fixed set of states from step 1. Recompute CIB with **300, 1,000, and
3,000 samples**, repeating with independent planning seeds. Record how often the
selected node changes, the gap between the leading candidates, and their score
uncertainty. Account for ties rather than treating every changed node as a
meaningful disagreement.

Keep common sampled futures across candidates, as the current estimator does.
Use separate, higher-sample futures to validate the estimated marginal benefits
of the leading choices; do not validate them on the samples used to select them.
If rankings change materially, rerun the fixed replay subset with a larger sample
count and compare paired final infections as well as runtime.

Improved stability and outcomes would implicate estimation noise. Stable rankings
and unchanged outcomes would weaken that explanation. An unbiased score estimate
does not guarantee that maximizing several noisy estimates selects the best node.

### 3. Separate ranking from candidate eligibility and stopping

**Question:** Is CIB's broader candidate pool helping or distracting it?

Currently, MIG considers susceptible neighbors of the infectious frontier and
requires a positive score. CIB considers all susceptible nodes and selects a node
even when every estimated score is zero.

On the same replay subset, compare original CIB with **frontier-restricted CIB**;
the latter is already supported by `candidate_policy = "frontier"`. Retain MIG
as the comparator. Separately test whether allowing CIB to skip a decision when
all estimated gains are zero changes outcomes or resource use. Do not change
eligibility, stopping, and Monte Carlo sample count together.

Improvement from the restricted pool would suggest that distant choices or their
estimation noise are unhelpful under this intervention schedule. This still would
not isolate only prediction horizon: MIG and CIB also define benefit differently.
MIG sums susceptible-neighbor risk reduction, while CIB counts all prevented
infections, including infection of the immunized candidate itself.

### 4. Test the mismatch between a single intervention and a dynamic policy

**Question:** Does CIB's scoring assumption fit the actual sequence of actions?

The current CIB estimator asks how much immunizing a node now reduces expected
final infections **if there are no further immunizations**. The actual dynamic
policy can intervene again at later steps. CIB could therefore prioritize a
distant threat that a later action could handle.

First test a **single remaining intervention** at fixed observed states: select
one node, then allow the outbreak to finish without additional immunizations.
Compare MIG and sufficiently well-estimated CIB on fresh paired futures sampled
from those states. This matches the objective the CIB estimator actually scores.

If CIB helps in that test but not during repeated intervention, investigate a
small policy-rollout variant: immunize each candidate now, transmit one step,
then simulate a fixed MIG policy using the remaining budget. Rank candidates by
expected final infections under that continuation. Planning futures must remain
independent of the evaluation future.

The rollout variant is a new algorithm, not a runtime optimization. Report it
separately from original CIB, including its computation cost. A single-intervention
advantage would be evidence consistent with this mismatch, not proof by itself.

### 5. Check activity heterogeneity and network structure

**Question:** Does the current regime contain important downstream differences
that a local score cannot distinguish?

Across the nine saved activity realizations, **931 of 1,035 node activities
(90.0%) equal the 0.45 floor**. Increasing the floor strengthened transmission
but also removed much of the activity variation. This observation does not show
that clipping caused the result.

As a controlled extension, use activities with more variation and calibrate
transmission through untreated pilots to seek comparable spread, size, and depth.
Choose settings from outbreak diagnostics, not from which method performs best.
Comparable depth alone will not make the regimes identical, so report the other
differences too.

Also build a small structural check with competing branches that look similar
locally but lead to different downstream populations. Use exact calculations or
high-precision simulation where feasible to establish the expected CIB ranking.
Repeat node relabelings if local-score ties occur. This is a check that the method
can exploit a known downstream distinction, not evidence of typical performance.
Broader claims would then require another real network or a predeclared family
of synthetic community networks, rather than one favorable example.

## Recommended order and reporting

Begin with **same-state decision comparisons and ranking stability** on the fixed
90-scenario subset. Then test candidate restriction. These are smaller and easier
to interpret than another full sweep. Investigate sequential-policy assumptions
and additional network regimes if those checks leave the result unexplained.

Preserve the completed run as the reference. Change one factor at a time, report
paired infection differences and actual immunizations, and confirm promising
diagnostic findings on fresh scenarios. Keep budget caps separate and account for
shared activity realizations. Finding that MIG remains competitive is a valid
research outcome; the diagnostics should explain the result rather than search
until CIB wins.

## Supporting files

- [Run manifest and full configuration](../../output/3/manifest.json)
- [Raw method outcomes](../../output/3/raw.csv)
- [Untreated scenarios](../../output/3/untreated_scenarios.csv)
- [Per-outbreak paired differences](../../output/3/paired_outbreaks.csv)
- [Paired summaries and conditional intervals](../../output/3/paired_summary.csv)
- [Method means and computation times](../../output/3/method_summary.csv)
- [Run totals and spread frequencies](../../output/3/run_stats.json)
- [Experiment and runner guide](../../SUSTAINED_DYNAMIC_FOLLOWUP.md)
