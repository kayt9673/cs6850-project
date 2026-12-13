# Run the schedule experiment on two computers

The family split changes where computations run. The current defaults use a
shorter replication plan targeting roughly ten hours per computer. Each computer
uses all five budgets (2, 4, 6, 9, 12), the same sustained-spread settings, and the
same paired outbreak and planning seeds. Schedule parameters are tuned separately
at each budget. Confirmation uses fresh outbreaks and frozen tuning choices.

| Computer | Schedule families | Tuning evaluations | Maximum confirmation evaluations |
| --- | --- | ---: | ---: |
| A | Linear, exponential | 31,050 | 21,600 |
| B | Uniform, initial batch + gradual reserve, two-batch | 26,730 | 27,000 |

Both include static CIB and immediate CIB. Some parameter combinations also
produce identical integer schedules across the split. Those shared evaluations
are deliberate reproducibility checks; merging keeps only one copy. The tuning
work totals 57,780 evaluations across both computers, about 11.5% more than the
51,840 distinct evaluations in one unsplit run. Confirmation counts depend on
whether families select the same integer allocation. These counts do not promise
equal runtimes: schedules have different planning costs and containment rates.

Each computer can run tuning followed by its own confirmation **without waiting
for the other computer**. A family's tuning winner depends only on its own
candidates. After combining tuning results, the global dynamic winner is selected
from tuning alone; it is already among the independently confirmed family winners
or immediate CIB. No confirmation result is used to pick a new winner.

## Runtime target and research tradeoff

The default configurations now use **15 tuning outbreaks and 60 confirmation
outbreaks per activity realization and beta**, down from 50 and 200. All five
budgets, five schedule families, duration/shape parameter values, three activity
distributions, three activity realizations, both betas, five static plans, and
**300 Monte Carlo samples per CIB decision** are retained. Both computers use
identical trial counts to preserve paired comparisons and merge compatibility.

| Computer | Estimated tuning | Estimated confirmation | Estimated total |
| --- | ---: | ---: | ---: |
| A | 5.3 hours | 3.1–3.8 hours | **8.4–9.0 hours** |
| B | 5.5 hours | 4.5–5.0 hours | **10.0–10.5 hours** |

These are projections from the 186-call timing sample at 300 Monte Carlo samples
on the current Mac, not measurements of a completed run or hard time limits.
The two confirmation projections assume distinct family winners costing either
like sampled schedules or like immediate schedules; they are not confidence
bounds. Different hardware, activity realizations, selected schedules and system
load can move runtimes outside them. Allow roughly **8–12 hours on similar
hardware**, with extra margin if completion by a deadline is essential. Nothing
is automatically stopped at ten hours.

Coverage and the CIB algorithm are unchanged; **statistical precision decreases**.
There are 270 unique tuning outbreaks and 1,080 fresh confirmation outbreaks,
shared across budgets and strategies. Each static plan serves three tuning
outbreaks and twelve confirmation outbreaks. The smaller tuning sample makes
family-winner selection less stable; confirmation has less power to distinguish
small differences. For independent-outbreak comparisons, reducing 200 to 60
trials would increase standard errors by roughly `sqrt(200/60) = 1.83`, assuming
similar variance. Static comparisons still use five plan-level units per setting,
so that simple multiplier does not describe their entire uncertainty.

Keep the frozen tuning winner even if confirmation favors another schedule, and
present close results as uncertain. The shorter run tests the same research
question with fewer repetitions, not a narrower parameter grid.

The recorded timing evidence and calculation are in
[`analysis/schedule_runtime/README.md`](analysis/schedule_runtime/README.md).
The original unsplit `configs/dynamic_budget.json` is shortened identically.
Run commands and transferred folder names remain the same.

**If you already copied the code to the other computer, copy the updated configs
there before starting.** Existing runs made with 50/200 trials cannot resume
under the 15/60 settings or merge with them. Preserve those results and use a new
output folder for the shortened experiment. For example, use `schedule-a-short`
and `schedule-b-short` in place of the names below throughout the run, transfer,
and merge commands. No existing result folders are changed by this update.

## 1. Copy the same code and set up both computers

Use the **`cs6850-dynamic-budget` worktree**, not the other project checkout. The
split scripts and configs may not yet be committed, so cloning the repository or
copying a branch name alone may miss them. Copy this prepared source bundle to
both computers before starting:

```bash
# On the current Mac, from the dynamic-budget worktree:
cd /Users/kyledu/Classes/2026/INFO6850/cs6850-dynamic-budget
tar --exclude='__pycache__' -czf /private/tmp/cib-schedule-code.tar.gz experiment configs data requirements-schedule.txt README.md DYNAMIC_BUDGET_EXPERIMENT.md DYNAMIC_BUDGET_DISTRIBUTED.md analysis/schedule_runtime
```

Transfer `cib-schedule-code.tar.gz` by USB drive, AirDrop, or a shared folder. On
the second computer, extract it into a new project directory. For example:

```bash
mkdir -p ~/cib-schedule
cd ~/cib-schedule
tar -xzf ~/Downloads/cib-schedule-code.tar.gz
```

Run all commands below from the directory containing `experiment/`, `configs/`,
and `data/`. **Keep dataset paths relative** and leave both configuration files,
code, and datasets unchanged while running. The parent folder may differ between
computers. Do not choose different random seeds: matching seeds provide the
paired comparisons.

Use Python **3.11.15** and matching package versions on both computers, including
the computer used for the final merge. `requirements-schedule.txt` records the
four package versions checked by the experiment's reproducibility manifest.
The existing Mac environment already has these versions. On the second computer,
with that Python version available:

```bash
python3.11 --version
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-schedule.txt
```

On the current Mac, activate the existing environment instead:

```bash
source ~/.venvs/ml/bin/activate
```

Different operating systems or CPU types are allowed. Matching versions, input
hashes, code hashes, and shared outcomes are checked by default; the merger refuses to
silently pool incompatible runs. An explicit environment-difference option for
completed runs is described below. The same software versions cannot guarantee
identical numerical behavior on every platform, so shared-outcome validation is
also necessary.

## 2. Start one partition on each computer

**Computer A:**

```bash
python -m experiment.budget_split --config configs/dynamic_budget_a.json --output output/schedule-a
```

**Computer B:**

```bash
python -m experiment.budget_split --config configs/dynamic_budget_b.json --output output/schedule-b
```

Each command runs the tuning stage, saves its selection, then automatically runs
confirmation. Each stage reports a progress percentage and ETA. The folders are:

```text
output/schedule-a/             # or schedule-b on computer B
  tune/
    raw.csv
    manifest.json
    selection.json
    activities-*.csv
    ...summaries and plots...
  confirm/
    raw.csv
    manifest.json
    activities-*.csv
    ...summaries and plots...
```

The per-computer tuning selection is provisional only in the sense that its
**overall** winner is the best among that computer's candidates. Its family
winners are final tuning choices. Use the combined report for the overall
research conclusions.

## 3. Pause and resume

Ctrl+C requests a pause after the current evaluation. A second Ctrl+C can abandon
unfinished work. An unexpected termination may lose the current evaluation and
unflushed batch, which are deterministically recomputed. Completed rows are saved
in `raw.csv`, with no growing separate checkpoint log.

Resume **the same partition root**, not its `tune/` or `confirm/` subdirectory:

```bash
# Computer A:
python -m experiment.budget_split --config configs/dynamic_budget_a.json --resume output/schedule-a

# Computer B:
python -m experiment.budget_split --config configs/dynamic_budget_b.json --resume output/schedule-b
```

The wrapper resumes tuning if necessary and starts/resumes confirmation after
tuning is complete. It validates completed tuning on later resumes without
rerunning its simulations. If both stages are complete, resuming only regenerates
reports. Keep code, settings, dependencies and inputs unchanged for resume.

## 4. Transfer the completed results to one computer

Wait until each terminal reports **`confirm complete`**. On computer B, package
its entire partition folder:

```bash
tar -czf schedule-b-results.tar.gz -C output schedule-b
```

Copy `schedule-b-results.tar.gz` to computer A, for example into its Downloads
folder, using USB, AirDrop, or a shared folder. Then, from the project directory
on A, extract it into a new destination:

```bash
mkdir -p output/imported
tar -xzf ~/Downloads/schedule-b-results.tar.gz -C output/imported
```

This produces `output/imported/schedule-b/tune/` and `confirm/`. Use an empty
import destination for each transfer; do not extract over a live run or combine
CSV files manually. Transfer **both stages and their manifests, selection and
activity snapshots**, not just `raw.csv`. Copying the entire folder is simplest.
No Python environment or original machine's absolute path is needed in the
results archive.

If merging on B or a third computer, transfer both result folders and the same
source bundle instead. Adjust the two input paths in the next command.

## 5. Combine and generate the final reports

On A, using the same source and environment:

```bash
python -m experiment.budget_merge --part-a output/schedule-a --part-b output/imported/schedule-b --output output/schedule-combined
```

The destination must be new. By default, the merger:

1. Verifies complete trial/cell coverage, disjoint family assignments covering all
   five families, identical experimental settings, source code, data and Python/package versions.
2. Verifies each confirmation used its frozen tuning selection and that shared
   baseline/schedule outcomes and activity snapshots agree between computers.
3. Deduplicates shared evaluations, rebuilds the combined tuning selection and
   confirms that all its selected candidates have fresh confirmation outcomes.
4. Generates combined CSV summaries and plots without running outbreak simulations.

It writes to a temporary directory first and publishes the final destination
only after both stages have been validated and processed. Source results are
preserved. If it rejects a run, address the mismatch or resume an incomplete run;
do not bypass checks or average conflicting duplicates.

### Completed runs from different Python/package environments

If the only incompatibility is Python/package versions, explicitly opt into
environment differences. For results already located at `output/schedule-a` and
`output/schedule-b` on this laptop:

```bash
python -m experiment.budget_merge --part-a output/schedule-a --part-b output/schedule-b --output output/schedule-combined --allow-environment-differences
```

This flag permits only environment differences. Complete trial coverage, matching
experimental settings and inputs, frozen tuning selections, exact equality of
shared scientific results, and byte-identical activity snapshots are still
required. Original code hashes must match across all source runs. All code other
than `budget_merge.py` must also match the analysis checkout; the merger itself
can be updated after simulations finish. This narrowly scoped exception allows
an updated merge tool to process completed runs without modifying their manifests.

Each combined stage manifest identifies itself as `merged_analysis` and records
the analysis environment separately from the original per-stage environments.
`merge_provenance.json` preserves original and current code hashes, environment
differences, source file hashes, and counts of shared evaluations checked.
`MERGE_NOTES.md` summarizes those checks and provides the research caveat:
agreement on shared evaluations supports combining the results but does not
prove that every unshared schedule would behave identically in both environments.
Disclose the differing environments when reporting the research.

The default remains strict. This option does not change simulation/resume checks
and does not alter the original result folders. If shared results disagree, the
merge still fails and no final output directory is published.

Useful outputs:

| Path under `output/schedule-combined/` | Meaning |
| --- | --- |
| `confirm/performance.png` | Main performance across budget caps; each family uses its tuning-selected parameters |
| `confirm/selected_allocations.png` | Selected spending curves at each budget |
| `confirm/paired_summary.csv` | Paired infection differences versus static and immediate CIB |
| `confirm/frozen_choices.csv` | Family and overall tuning winners by budget |
| `tune/parameter_search_B*.png` | Full tuning grids |
| `tune/selection.json` | Global choices made using tuning data only |
| `tune/raw.csv`, `confirm/raw.csv` | Complete deduplicated evaluation rows |
| `merge_provenance.json` | Input hashes, family assignments and source timing totals |
| `MERGE_NOTES.md` | Validation summary, original/analysis environments and any environment-related research caveat |

Merged folders are analysis outputs; use the original partition folders to
resume simulations. If source results change, merge again into a new destination.
The main curves are descriptive means; use the paired summaries and condition-level
results to assess uncertainty. Duplication across machines adds **no independent
trials**. Shared rows retain the first source's timing measurements; the provenance
file separately records each source's measured compute time, including duplicate
work. Neither total is a direct estimate of parallel elapsed wall-clock time.
