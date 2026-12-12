# Timing basis for the shorter schedule experiment

The timing benchmark completed in 130.65 seconds and measured 180 dynamic CIB
evaluations plus six static plans at **300 Monte Carlo samples**. It sampled both
betas, all three activity distributions and all five budgets. It used activity
replicate 0 and one tuning plus one confirmation outbreak per activity/beta:
12 distinct outbreak cases, paired across budgets. For each budget/outbreak it
evaluated immediate CIB and one uniformly sampled non-immediate schedule from
each computer's partition. Static planning was timed at B=6.

These are timing data, not experimental evidence about which schedule is best.
In particular, the static rows' `infected=0` is a placeholder: those calls timed
planning only and did not evaluate static outbreak outcomes.

Files:

- `baseline_timings.csv`: individual measured call durations.
- `baseline_metadata.json`: original 50/200-trial configs and benchmark design.
- `baseline_projections.json`: original weighted runtime extrapolations.
- `shortened_projections.json`: projections for 15/60 trials.

Tuning projections weight each partition's sampled non-immediate cost by its
number of distinct non-immediate schedules at each budget, add immediate cost,
and scale to the configured activity realizations and trials. Confirmation
projections assume distinct family winners, costing either like the sampled
partition schedules or like immediate CIB; these are scenarios, not confidence
limits. Deduplication of winners can reduce work. Static planning was extrapolated
proportionally to budget and the number of settings/plans; its contribution is
small and approximate.

Both stage trial counts are now 30% of the former counts. The static-plan count
has not changed, so static planning should not be scaled down with trial count.
For each stage the new estimate is:

```
new_hours = static_planning_hours + 0.30 * (old_hours - static_planning_hours)
```

The static allowance is approximately 0.144 hours per computer per stage. This
produces 8.38–9.05 hours total for A and 9.98–10.48 hours for B. The calculation
assumes the sample represents other activity realizations and outbreaks, and
excludes meaningful overhead from interruptions or slower hardware. CSV/report
costs were not included. Budget roughly 8–12 hours on comparable hardware; these
small-sample estimates cannot enforce a ten-hour deadline.

The revised defaults preserve all conditions and the 300-sample CIB algorithm.
They reduce repetition and thus precision: 15 tuning and 60 confirmation trials
per condition, with five static plans reused on 3 and 12 outbreaks respectively.
No full experiment was run to produce these runtime projections.
