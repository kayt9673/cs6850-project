# Running the adaptive-versus-immediate experiment

The implementation follows [the research plan](ADAPTIVE_VS_UPFRONT_RESEARCH_PLAN.md).
It compares immediate CIB, adaptive CIB, adaptive MIG, and immediate AR after
observing the same initial infection. Each outbreak starts from one uniformly
chosen node. Immediate policies immunize before any transmission; adaptive
policies select at most one node before each wave.

## Main experiment (approximately six hours)

From the project root, use the environment from the earlier experiments:

```bash
source /Users/kyledu/Classes/2025/4782/dora-implementation/code/.venv/bin/activate
python -m experiment.adaptive_upfront --config configs/adaptive_upfront.json --output output/adaptive-upfront-full
```

The named output folder makes the resume command unambiguous. It must not already
exist when starting a new run. Omit `--output` to use the next numbered `output/N`
folder instead. The runner prints the full output path at startup.

To keep the Mac awake during an unattended run, prefix the run command with
`caffeinate -i`:

```bash
caffeinate -i python -m experiment.adaptive_upfront --config configs/adaptive_upfront.json --output output/adaptive-upfront-full
```

The full config uses football; three activity distributions with three
independent realizations each; floor 0.45; beta 0.3/0.5/0.7/0.9; budgets
1/2/4/6/9/12 nodes; **50 outbreak trials per realization and beta**; and 300 CIB
samples per decision. This gives **1,800 unique scenarios and 43,200 policy
evaluations**. The current estimate is **5.5 hours of active computation**, aiming
for roughly six hours on this Mac. Actual elapsed time can be longer.

The original 200-trial configuration is preserved as
`configs/adaptive_upfront_200_trials.json` (172,800 evaluations, roughly 22 hours
of active computation). Only the number of outbreak trials changed: all methods,
budgets, transmission rates, activity realizations, and CIB sample counts are
retained. Conditional sampling uncertainty is approximately twice as large with
50 trials as with 200, assuming similar outcome variability. The research question
is unchanged, but small differences and precise crossover boundaries will be
harder to establish. Confirm promising regions on fresh trials.

Progress prints at approximately 5% milestones or every 30 seconds after a
policy evaluation completes. The displayed ETA extrapolates from the current
session and can vary substantially as transmission strength changes.

## Pause and resume

Press **Ctrl+C once** to finish the current policy evaluation, save every
completed result, and exit. SIGTERM requests the same graceful pause. Pressing
Ctrl+C again abandons the current unfinished evaluation and saves earlier
completed evaluations.

Continue using:

```bash
python -m experiment.adaptive_upfront --config configs/adaptive_upfront.json --resume output/adaptive-upfront-full
```

For a numbered output folder, substitute the actual folder printed at startup.
Use the same configuration, source files, datasets, Python, and package versions
until the run finishes; resume verifies their recorded hashes and versions.

The results CSV is the checkpoint. It is synchronized to disk every 12 completed
evaluations, with at most 12 pending rows held in memory. There is no growing
checkpoint log or saved collection of Monte Carlo samples. After forced
termination or power loss, resume discards a torn final CSV record and replays
unsaved evaluations. It can also rebuild a small initial CIB plan for the partly
completed outbreak. Previously durable results are skipped, not duplicated.

A zero-length `.run.lock` prevents two processes from writing the same folder.
The operating system releases the lock when a process exits or crashes; the
file itself can remain. No manual lock removal is needed. Recovery assumes
previously durable data and the underlying filesystem remain intact.

If interruption occurs during report generation, use the same resume command.
The runner rebuilds reports from the complete raw CSV without repeating policies.

## Validation and benchmark

The validation config uses 20 CIB samples and four unique football scenarios at
two betas and three budgets: 48 policy evaluations. It checks the complete run
and report pipeline, not research effectiveness.

```bash
python -m experiment.adaptive_upfront --config configs/adaptive_upfront_validation.json
```

The benchmark config keeps the full parameter grid and 300 CIB samples, with
one outbreak trial per activity realization and beta: 36 unique scenarios and
864 evaluations. It is a timing pilot, too small to support outcome conclusions.

```bash
python -m experiment.adaptive_upfront --config configs/adaptive_upfront_benchmark.json
```

The current 50-trial run has 50 times as many scenarios as this benchmark. Estimate sweep
time from total `compute_seconds`, not the sum of `runtime_seconds`, because
the latter includes reusable initial planning costs for each policy separately.
One trial per setting gives a rough timing estimate and cannot characterize
slow-outbreak tails precisely. Validation/benchmark runs cannot be resumed into
the full config; start a separate full run.

The completed implementation benchmark is in
`output/adaptive-upfront-benchmark/`. It recorded **396.34 seconds (6 minutes
36 seconds)** of evaluation computation for 864 evaluations. Scaling by 50
gives **5.50 hours of active computation** for the current configuration. Scaling
by 200 gives about 22 hours for the archived larger configuration. The estimate
comes from only one trial per setting and is not a guarantee of finishing within
six hours.

The benchmark process reported 801.64 seconds of elapsed wall time and 395.90
seconds of CPU time. The roughly 405-second gap beyond recorded evaluation
time was not explained, so elapsed wall time should not be treated as a clean
throughput measurement. Sleep, interruptions, and competing workloads can
extend the full run. See `runtime_estimate.json` in the benchmark folder for
the original 200-trial extrapolation and timing caveats; the current 50-trial
estimate is one quarter of that extrapolation. High-transmission settings dominate the
cost: beta 0.9 accounted for about 69% of recorded evaluation computation.

## What is shared and what is recorded

Each scenario's initial seed and directed live-edge future are shared across
policies and budgets. That future is used only to advance infection and is never
passed to the planning score functions. The initial infected node is excluded
from every immunization candidate set.

CIB policies share planning randomness for their first decision. Planning seeds
also remain fixed across budgets within an outbreak. Consequently B = 1 produces
exactly the same CIB choice and outcome under immediate and adaptive deployment.
This is checked automatically during reporting.

Immediate CIB recomputes marginal benefits after each selected node while the
infection state stays fixed. Because this greedy ordering does not depend on
the requested stopping budget, the runner extends and reuses its prefixes across
budgets within the same outbreak. This preserves results and avoids recomputing
the same initial selections. Adaptive CIB replans using each observed state.

MIG is the existing budget-constrained adaptation: susceptible frontier neighbors
are eligible, and the selected score must exceed the configured threshold (zero
by default). The earlier `local` API on `main` remains available for old configs;
this experiment explicitly calls the MIG score. CIB uses the exact shortcut
that skips candidates outside a sampled baseline cascade because their benefit
in that sample is zero.

`raw.csv` records scenario identifiers, activity/planning/evaluation seeds, seed
degree, budget, final infections, immunizations, protected node IDs, successful
transmission waves, untreated size/depth, and the following times:

- `compute_seconds`: actual work for this evaluation, including newly computed
  initial-plan entries. Sum this to estimate sweep computation. Rebuilding a
  cached prefix after interruption can add recovery work; work lost before a
  checkpoint is not represented by durable rows.
- `runtime_seconds`: approximate standalone policy cost, including any initial
  planning cost reused from another budget. Do not sum this for wall-time estimates.
- `initial_planning_seconds`: cost of the relevant immediate CIB plan prefix.
  Adaptive methods have zero in this column; their planning is included in their
  evaluation runtime.

When budget covers the seed's neighborhood, the runner separately simulates
immunizing all neighbors and verifies that final infections equal one. It records
`containment_feasible` and `containment_infected` rather than silently replacing
a heuristic's chosen nodes. Thus failures of greedy CIB to achieve a feasible
containment solution remain visible in its actual results.

## Reports

- `manifest.json`: configuration and reproducibility hashes.
- `activities-*.csv`: the generated activity assignments.
- `untreated_scenarios.csv`: one row per unique outbreak, without repeats for
  policies or budgets.
- `method_summary.csv`: means and timing by method and fixed parameter setting.
- `paired_outbreaks.csv`: per-outbreak differences for the principal CIB contrast
  and the additional policy comparisons.
- `paired_summary.csv`: paired mean differences in **percentage points**,
  approximate conditional 95% t intervals, win/tie/loss counts, and differences
  in immunizations used. Includes all trials and untreated-depth subgroups.
- `crossover_by_realization.csv`: the principal adaptive-CIB minus immediate-CIB
  contrast, with each activity realization separate.
- `crossover_descriptive.csv`: equally weighted descriptive means across activity
  realizations, with their range; no pooled confidence interval is claimed.
- `containment_checks.csv`: outcomes where immediate seed containment was feasible,
  including the number of evaluations where each heuristic allowed further spread.
- `run_stats.json`: counts, recorded computation time, and untreated spread rates.
- PNG/PDF heatmaps for each realization and the descriptive average, plus infection
  percentage versus budget curves. Negative paired differences favor adaptation.

Intervals are conditional on a fixed activity assignment and are not corrected
for multiple comparisons. Budget repeats are paired observations, not new
independent outbreaks. Read the per-realization table before interpreting the
descriptive average. A cell's negative mean alone does not establish an adaptive
advantage or a stable threshold. Report actual immunizations alongside infections.

Rebuild reports from a completed run with:

```bash
python -m experiment.allocation_reporting output/adaptive-upfront-full
```

## Optional diagnostics

To test intervention speed, copy the config and change `per_step` to 2 or 4.
To add the delayed fixed-plan control, append `"delayed_cib"` to `methods` in a
copied config. It uses the same initial CIB plan as immediate CIB, deploying its
next scheduled target at each opportunity. Infected targets are skipped without
replacement; that opportunity is lost. Its paired contrasts are included
automatically. These variants require new output folders.

Higher `mc_samples` can be tested on a small copied config for sensitivity to
ranking noise. These diagnostics are supported but are not enabled in the
principal full config.

## Verification

```bash
python -m unittest discover -s tests -v
```

Tests cover known-seed planning, exact prefix reuse, B = 1 identity, containment,
delayed-target handling, the MIG score, the exact CIB shortcut, scenario pairing,
paired difference units, graceful pause, abrupt process death, torn CSV recovery,
deterministic resumed outcomes, output locking, manifest rejection, and rebuilding
interrupted reports. The small football validation run additionally exercises the
real dataset and figure generation.

Implementation validation completed successfully: all 31 tests passed, followed
by a successful rerun of the eight allocation-specific tests with the optional
delayed-plan reporting path included. The football validation run completed 48
evaluations and the timing pilot completed 864. The current 43,200-evaluation
research run has not been launched.

Changing trial count requires a new run, not resuming an existing 200-trial run
under the smaller config. To continue an older 200-trial run, use
`configs/adaptive_upfront_200_trials.json` with its original output folder.
