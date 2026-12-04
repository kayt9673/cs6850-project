# Sustained-spread dynamic follow-up

## Purpose and design

Test whether dynamic CIB improves on the adapted MIG baseline when sustained
cascades are common. Earlier runs mostly died at the initial seed, and CIB did
not consistently beat MIG even in their small deeper-outbreak subsets. This is
a separate exploratory stress test; its outcome is allowed to favor either method.

| Setting | Full follow-up |
| --- | --- |
| Dataset | Existing football graph, 115 nodes and 613 undirected edges |
| Outbreak model | Activity-dependent independent cascade, `p_uv = beta * a_u * a_v` |
| Activity distributions | Exponential, power law, negative binomial |
| Activity realizations | Three independently seeded draws per distribution |
| Activity floor | 0.45, increased from the previous follow-up's 0.15 |
| Transmission parameter | 0.5 and 0.7 |
| Initial infections | One uniformly selected seed |
| Budget caps | 5% and 10%, rounded to 6 and 12 nodes |
| Intervention timing | At most one node before each transmission step |
| Methods | Dynamic AR, adapted MIG, pure CIB; no static plans or hybrid sweep |
| CIB planning | 300 Monte Carlo samples per decision |
| Outbreak evaluations | 200 per activity realization and beta |
| Master seed | 20261128 |

There are `3 distributions * 3 realizations * 2 betas * 200 trials = 3,600`
unique untreated outbreak scenarios. Each is evaluated at two budget caps with
three methods, giving **21,600 evaluations**. All outbreaks are retained,
including those that die immediately.

Activity realizations are held fixed across betas, budgets, and methods.
Within each realization and beta, outbreak trials have separate random streams.
An outbreak's initial seed and directed live-edge scenario are shared by every
method and both budget caps. Planning uses a separate random stream; CIB does
not see the realized evaluation future. Trial numbers repeat across activity
realizations, so identify an outbreak by network, activity distribution,
activity replicate, beta, and trial together.

The previous intervention rules are reused without changing their scores. MIG
considers susceptible neighbors of the infectious frontier and requires a
strictly positive score. CIB and AR consider all susceptible nodes. MIG remains
the budget-constrained adaptation used in the prior experiments, rather than a
replication of the full Shang et al. model. The comparison tests these complete
decision rules; candidate eligibility and stopping rules also differ.

## Run on this Mac

From the project root, activate the same environment used for the earlier runs:

```bash
source /Users/kyledu/Classes/2025/4782/dora-implementation/code/.venv/bin/activate
python -m experiment.sustained_dynamic --config configs/sustained_dynamic.json
```

The runner prints its next numbered output folder, percentage, elapsed time,
and a rough ETA. Percentage counts completed method evaluations. ETA uses the
current session's average speed and can change as the settings change.

To keep macOS awake during an unattended run, the run command can instead be:

```bash
caffeinate -i python -m experiment.sustained_dynamic --config configs/sustained_dynamic.json
```

## Pause and resume

Press **Ctrl+C once** to finish the current method, save all completed results,
and exit. SIGTERM requests the same graceful pause. A second Ctrl+C abandons the
unfinished method and saves previously completed methods.

Resume with the same configuration and the folder printed at startup:

```bash
python -m experiment.sustained_dynamic --config configs/sustained_dynamic.json --resume output/N
```

Replace `output/N` with the actual folder. Resume verifies configuration,
dataset hashes, Python/package versions, and experiment source hashes. Keep
these unchanged until the run is finished. A completed run can also be resumed
to regenerate interrupted summaries or plots without rerunning simulations.

For crashes, forced termination, or power loss, the runner resumes from the last
durable CSV row, removes a torn final record if necessary, and deterministically
replays unfinished work. It may repeat up to one 12-evaluation batch and the
unfinished method. As with the original runner, this assumes the filesystem and
previously saved records remain intact.

`raw.csv` and `manifest.json` are the checkpoint. There is no separate growing
checkpoint log and no saved Monte Carlo samples or per-step histories. Only the
pending batch is held in memory. A zero-length `.run.lock` prevents simultaneous
processes from writing to the same folder; the OS releases its lock after an exit
or crash, so it needs no manual cleanup.

## Outputs and interpretation

- `raw.csv`: Every method outcome, infected and immunized counts, successful
  transmission waves, untreated size/depth, seeds, activity realization, and
  compute time.
- `activities-*.csv`: The nine generated activity snapshots.
- `untreated_scenarios.csv`: One row per unique outbreak, rather than repeating
  the same outbreak for each budget and method.
- `depth_counts.csv`: Untreated depth groups: 0, 1, 2–3, 4–9, and 10+ waves.
- `method_summary.csv`: Means and compute costs at each fixed activity
  realization, beta, budget, and method.
- `paired_outbreaks.csv`: Per-outbreak CIB–MIG and CIB–AR comparisons.
- `paired_summary.csv`: Mean paired infection difference, approximate 95% t
  interval, immunization difference, and win/tie/loss counts. Negative infection
  differences favor CIB. Includes all outbreaks and each untreated depth group.
- `run_stats.json`: Unique scenario count, spread frequencies, and total recorded
  method computation time.
- Two figures in PNG/PDF: untreated depth and CIB versus MIG by activity
  realization, beta, and budget.

Summaries keep activity realizations and budgets separate. Paired intervals
describe outbreak/planning variability conditional on that activity realization;
they do not quantify uncertainty across datasets or activity realizations. Check
whether a finding repeats across all three realizations. The many exploratory
comparisons have no multiple-testing correction, and small depth subgroups can
have very uncertain means. Do not count the two budget caps as independent
outbreak replications.

Depth always means the number of successful transmission generations, excluding
the final empty simulation step. Subgroups use **untreated** depth so that all
methods are compared on the same scenarios, including outbreaks they stop early.
Final infection count is the primary outcome; report actual immunizations used
alongside it because a budget cap need not be spent.

To rebuild tables and figures from a completed run:

```bash
python -m experiment.sustained_reporting output/N
```

## Research scope

The research question and propagation mechanism are preserved. Raising the
activity floor clips low activities, changing both transmission strength and
activity heterogeneity. This is an intentionally high-activity football regime,
not evidence that such conditions describe the original datasets in practice.
Comparisons between methods within this run are the main evidence; differences
between the old and new runs cannot be attributed to depth alone.

If CIB wins consistently, that supports a conditional advantage in these
sustained-spread settings. If MIG remains competitive, low depth alone is an
insufficient explanation of the previous findings. CIB's Monte Carlo noise,
greedy choices, and assumption of no later immunizations in each marginal
benefit estimate remain possible explanations to investigate. Its downstream
objective does not guarantee a better sequence of dynamic decisions.

## Small benchmark and runtime estimate

`configs/sustained_dynamic_benchmark.json` preserves all full-run settings and
all nine activity realizations, but uses five trials instead of 200. This gives
90 unique outbreaks and 540 evaluations, including 180 CIB evaluations at the
full 300-sample planning setting. It is a separate run and is not resumable into
the full configuration.

```bash
python -m experiment.sustained_dynamic --config configs/sustained_dynamic_benchmark.json
```

Measured on this Mac using the environment above:

| Quantity | Measurement |
| --- | ---: |
| Baseline wall time, including reporting | 186.02 seconds (3 minutes 6 seconds) |
| Recorded method computation time | 185.24 seconds |
| Mean CIB evaluation time | 1.03 seconds |
| Full-run estimate, scaling by 40 | 2.07 hours (about 2 hours 4 minutes) |
| Practical time allowance | **1.5–3 hours** |

The baseline is saved in `output/sustained-dynamic-benchmark/`. Its
`runtime_estimate.json` records the calculation. Resampling complete paired
outbreak blocks within each activity realization and beta gives an approximate
conditional 95% bootstrap range of 1.83–2.28 hours for computation. Each block
keeps both budgets and all methods together, rather than treating their times
as independent. The broader 1.5–3 hour allowance accounts for the small sample,
unobserved slow outbreaks, and changes in machine load or temperature; it is
not a statistical confidence interval. The full run has not been executed.

The baseline also checks the intended spread regime: 78.9% spread beyond the
seed, 57.8% reached at least four untreated waves, and 33.3% reached ten or more.
At beta 0.5, 37.8% reached four waves; at beta 0.7, 77.8% did. These are descriptive
calibration statistics from 90 scenarios, not final method-comparison results.
No trials or parameter settings were removed based on which method won.

## Verification

Run the test suite with:

```bash
python -m unittest discover -s tests -v
```

Tests exercise matched evaluation randomness, separate activity realizations,
untreated depth recording, SIGTERM pause, abrupt process death with an unfinished
CSV batch, a torn final CSV record, deterministic resume versus fresh results,
manifest mismatch rejection, writer locking, and report regeneration.
