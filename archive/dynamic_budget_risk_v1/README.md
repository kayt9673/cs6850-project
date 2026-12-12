# Archived risk-threshold budget experiment

These are the exact pre-replacement experiment sources, configs, and guide.
They implement one-per-wave, immediate, and next-wave-risk-controlled CIB/MIG,
not the new schedule-family search. Existing output/dynamic-budget-* directories
at the worktree root belong to this version.

To resume the earlier paused full run, use this archived code as the working
package (the data symlink points back to the worktree datasets):

```bash
cd /Users/kyledu/Classes/2026/INFO6850/cs6850-dynamic-budget/archive/dynamic_budget_risk_v1
source /Users/kyledu/Classes/2025/4782/dora-implementation/code/.venv/bin/activate
python -m experiment.budget_experiment --config configs/dynamic_budget.json --resume ../../output/dynamic-budget-full
```

Resume still requires the saved code/input/environment hashes to match. This
archive does not change or delete old results. Use the root guide for the new
CIB schedule experiment.
