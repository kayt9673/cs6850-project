# Merge validation and environment record

Environment differences explicitly allowed: True.
Shared evaluations checked exactly: tuning 5,940; confirmation 12,960.
Source code, inputs, settings, complete trials, frozen tuning selections, shared scientific outcomes and activity snapshots passed validation.
The current merger may differ from the original merger; all other simulation/reporting code must match. Original and current code hashes are preserved in merge_provenance.json.

## schedule-a
- tune: Python 3.12.4; numpy 1.26.4, networkx 3.2.1, pandas 2.2.2, matplotlib 3.8.4
- confirm: Python 3.12.4; numpy 1.26.4, networkx 3.2.1, pandas 2.2.2, matplotlib 3.8.4

## schedule-b
- tune: Python 3.11.15; numpy 2.4.4, networkx 3.6.1, pandas 3.0.2, matplotlib 3.10.8
- confirm: Python 3.11.15; numpy 2.4.4, networkx 3.6.1, pandas 3.0.2, matplotlib 3.10.8

## Analysis environment
Python 3.11.15; numpy 2.4.4, networkx 3.6.1, pandas 3.0.2, matplotlib 3.10.8

## Interpretation
Runs used differing Python/package versions. All shared evaluations and activity snapshots agree exactly, supporting this combined analysis. This does not establish that every unshared schedule would behave identically under both environments. Disclose the differing environments when reporting the results.
