# Dynamic budget allocation under sustained outbreaks

## Research question and earlier evidence

Does letting a dynamic policy choose how many immunizations to deploy at each
step improve on a one-node-per-wave response, and how does it compare with
immediate deployment of the same available budget?

In the original completed run (`output/1`), static CIB averaged 1.399% infected
and 73.19 immunizations, while dynamic CIB averaged 1.903% infected and only
1.20 immunizations. These averages span different network sizes and budgets.
Static spent its full budget before infection began. Dynamic could spend only
one node per wave and often stopped after one step. Static could also immunize
the would-be seed; approximately 16.2% of its evaluations had zero infections.
Thus the original difference cannot be attributed to allocation speed alone.

This experiment starts every policy at the same **known initial infected node**,
before its first transmission opportunity. Infected nodes cannot be immunized.
Every policy gets the same total budget cap and realized outbreak scenario. The
immediate policy responds to a detected outbreak; it is not the original
pre-outbreak static planner.

## Allocation rules

Each rule is tested with pure CIB and the existing adapted MIG score:

| Rule | Spending schedule |
| --- | --- |
| `one` | At most one immunization before each transmission wave. |
| `upfront` | Greedily use the available budget at the initial state, then make no later interventions. |
| `adaptive_1` | Repeatedly immunize while expected next-wave infections exceed one. Stop when the target is reached, no eligible selection remains, or the budget runs out. Reconsider after the next wave. |

The adaptive rule can spend zero, one, or multiple units, including all remaining
budget. It neither acquires extra budget nor observes future transmissions.

For infectious frontier F, all previously infected nodes I, and protected nodes P,
the allocation signal is:

\[
q(F,I,P)=\sum_{v\notin I\cup P}
\left[1-\prod_{u\in F\cap N(v)}(1-p_{uv})\right].
\]

This is the exact expected number of new infections in the next independent
cascade wave. Recompute q and the ranking after each immunization. If q is already
at most the target, keep the budget for a later wave. A target of one is a heuristic,
not a guarantee of containment or optimal spending. The optional sensitivity
configuration compares targets 0.5, 1, and 2; lower targets are more aggressive.
No target is selected based on whether CIB wins.

CIB ranks all susceptible candidates using 300 Monte Carlo samples per decision.
Its marginal estimate still assumes no further immunizations. MIG retains
frontier-neighbor eligibility and positive-score stopping; `mig_upfront` may
therefore leave budget unused. Within a ranking, only the allocation schedule
changes. A distant CIB selection may not reduce next-wave risk immediately,
potentially consuming several units before reaching the target. Measure this
interaction rather than assuming it helps.

## Main design and outbreak calibration

`configs/dynamic_budget.json` uses football (115 nodes, 613 edges), the same
transmission model `p_uv = beta * a_u * a_v`, and:

- Three activity distributions with three independent realizations each.
- Activity floor **0.45**, beta **0.5 and 0.7**, matching the sustained follow-up.
- Budgets **2, 6, and 12 nodes**; one uniformly chosen initial infection.
- **50 trials** per realization/beta, two rankings, and three allocation rules.

This is **900 unique scenarios and 16,200 policy evaluations**. It is smaller than
the prior 200-trial follow-up, so conditional estimates will be less precise.
Each scenario is shared across policies and budgets; planning randomness is
separate. Schedules using the same ranking share their planning seed, so their
first common decision is identical. Activities remain fixed across betas and
budgets. Repeated rows are paired outcomes, not additional independent outbreaks.

An untreated calibration used separate evaluation RNG streams with 200 trials
per realization/beta and no method comparisons:

| Beta | Scenarios | Spread beyond seed | At least 4 waves | At least 10 waves | Mean infected |
| --- | ---: | ---: | ---: | ---: | ---: |
| 0.5 | 1,800 | 71.5% | 42.3% | 17.9% | 13.61 |
| 0.7 | 1,800 | 84.2% | 69.4% | 57.2% | 48.07 |
| Both, equally weighted | 3,600 | 77.8% | 55.9% | 37.6% | 30.84 |

The prior sustained follow-up had 76.5% spreading, 51.4% reaching four waves,
and 30.6% reaching ten. The new settings provide comparable sustained spread.
Calibration does not guarantee exact final percentages. **All trials remain in
the main analysis**; short outbreaks are not rejected. Successfully shortening
a treated outbreak is a desired outcome.

Calibration data are in `output/dynamic-budget-spread-check/`. The optional
`dynamic_budget_floor_comparison.json` adds floor 0.05; it is not the main run.
The 0.45 floor clips activity variation and limits generalization, as before.

## Run, pause, and resume

Use the isolated worktree on branch `dynamic-budget-allocation`:

```bash
cd /Users/kyledu/Classes/2026/INFO6850/cs6850-dynamic-budget
source /Users/kyledu/Classes/2025/4782/dora-implementation/code/.venv/bin/activate
python -m experiment.budget_experiment --config configs/dynamic_budget.json --output output/dynamic-budget-full
```

The output folder must be new. Omit `--output` to use the next numbered folder.
The full experiment has not been run during setup.

Press **Ctrl+C once** to finish the current policy evaluation, save completed
rows, and pause. SIGTERM does the same. A second Ctrl+C abandons the unfinished
evaluation. Resume with:

```bash
python -m experiment.budget_experiment --config configs/dynamic_budget.json --resume output/dynamic-budget-full
```

Progress and rough ETA are printed throughout. Results are synchronized every
12 evaluations. Abrupt termination can replay one unfinished batch; a torn final
CSV record is removed. Resume checks configuration, code, dataset hashes, and
Python/package versions and prevents concurrent writers. Keep these unchanged
while paused. The resume command also rebuilds interrupted reports without
rerunning complete simulations.

`raw.csv` is the checkpoint, with no growing separate checkpoint log. Each row
has a compact per-wave spending/risk trace; no Monte Carlo worlds are saved.
Recovery assumes previously saved records and the filesystem remain intact.

## Outputs and interpretation

- `raw.csv`: outcomes, seeds, spending, largest batch, and allocation trace.
- `untreated_scenarios.csv` and `spread_summary.csv`: unique outbreaks and depth.
- `method_summary.csv`: infection and spending means, budget utilization,
  multi-node batch frequency, and runtime at each fixed setting.
- `allocation_steps.csv`: derived per-wave spending and risk; join its
  `evaluation_index` to `raw.csv` for the scenario identity.
- `paired_outbreaks.csv` and `paired_summary.csv`: adaptive versus one-per-wave,
  adaptive versus upfront, upfront versus one-per-wave, and CIB versus MIG under
  each schedule. Negative infection differences favor the named treatment.
- `containment_checks.csv`: whether the budget could surround the initial seed
  and whether an immediate heuristic still allowed spread. Budget 12 can protect
  all neighbors of any football seed; greedy CIB/MIG need not find that solution.
- PNG/PDF plots: infections, total immunizations, and initial spending by budget.

The primary contrast is adaptive versus one-per-wave **within the same ranking**.
Adaptive versus upfront tests whether reserving budget helps this heuristic;
it does not evaluate an optimal adaptive controller. CIB versus MIG additionally
changes score definitions and eligibility.

Report infections alongside actual immunizations. Improvement with greater
spending demonstrates a benefit of relaxed deployment under the same cap, not
necessarily greater effectiveness per immunization. Saving budget at a small
infection cost is a tradeoff. Depth strata use untreated depth to retain matched
comparisons. Plots pool descriptively; paired t intervals keep realizations
separate and have no multiple-testing correction. Three realizations give
limited evidence about activity-assignment variability.

Rebuild outputs with:

```bash
python -m experiment.budget_reporting output/dynamic-budget-full
```

Additional configurations: `dynamic_budget_sensitivity.json` for the target sweep
in a new folder, and `dynamic_budget_validation.json` for a quick smoke run. The
partial pre-change benchmark is retained as a timing artifact; its original
configuration is `dynamic_budget_legacy_benchmark.json`.

## Verification and timing

Tests cover the risk formula, multiple/deferred spending, budget conservation,
one-per-wave agreement with the existing dynamic policy, one-unit boundaries,
pairing, pause signals, forced process exit, torn CSV recovery, and deterministic
resume. Run them with `python -m unittest discover -s tests -v`.

The final timing baseline uses `dynamic_budget_benchmark.json`: all settings,
three trials instead of 50, and the full 300-sample CIB calculation. Its outputs
and measured extrapolation are in `output/dynamic-budget-sustained-benchmark/`.

The completed baseline contains **972 evaluations of 54 unique scenarios**. It
recorded **617 seconds (10.3 minutes)** of computation. Scaling by 50/3 gives
**2.86 hours of active runtime** for the 16,200-evaluation main run. Allow roughly
**2–5 hours while the computer remains awake**, given the small timing sample,
machine load, and longer cascades. The bootstrap range over paired scenario
blocks is 2.66–3.05 hours, conditional on this small sample; the practical range
is deliberately broader and is not a confidence interval.

The shell measured 5,871.89 seconds of wall time, much longer than both the
617.42 CPU seconds and the runner's active timing. The cause of that discrepancy
was not established. The estimate above is for active computation, not a promise
about elapsed time if the machine or process is suspended. To keep macOS awake
during an unattended run, prefix the Python command with `caffeinate -i`.

The pilot confirms variable allocation occurs: CIB's adaptive rule averaged
2.61 immunizations initially and 4.24 in total; 85% of its pilot evaluations
included a batch larger than one. These are behavior checks from the small
pilot, not final research conclusions. The full run is still pending.
