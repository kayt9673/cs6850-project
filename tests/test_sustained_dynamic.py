import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import pandas as pd

from experiment import sustained_dynamic as runner
from experiment.sustained_reporting import (CELL, SCENARIO, SEEDS, paired_outcomes,
                                            paired_summary)


class SustainedDynamicTests(unittest.TestCase):
    def config(self, root):
        edges = root / 'edges.csv'
        edges.write_text('source,target\n0,1\n1,2\n2,3\n3,4\n1,4\n')
        return dict(datasets=[dict(name='fixture', path=str(edges))], seed=123,
                    activities=['negative_binomial', 'exponential'], activity_replicates=2,
                    activity_floor=.45, betas=[.5, .7], budget_fractions=[.2, .4],
                    methods=['ar', 'mig', 'cib'], mc_samples=3, trials=2, seed_count=1,
                    seed_distribution='uniform', centrality='degree', per_step=1,
                    candidate_policy='all', mig_threshold=0., checkpoint_rows=4)

    def read(self, folder):
        return pd.read_csv(folder / 'raw.csv', dtype={key: 'uint64' for key in SEEDS},
                           float_precision='round_trip')

    def quiet_run(self, config, **kwargs):
        with redirect_stdout(io.StringIO()), patch('experiment.sustained_reporting.report'):
            return runner.run(config, **kwargs)

    def test_paired_design_depth_and_independent_activity_realizations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = self.config(root)
            self.quiet_run(c, output=root/'run')
            raw = self.read(root/'run')
            self.assertEqual(len(raw), runner.evaluation_count(c))
            self.assertEqual(raw.evaluation_index.tolist(), list(range(1, len(raw)+1)))
            self.assertEqual(raw['mode'].unique().tolist(), ['dynamic'])
            self.assertEqual(raw.activity_seed.nunique(), 4)
            shared = raw.groupby(SCENARIO)
            self.assertTrue((shared.evaluation_seed.nunique() == 1).all())
            self.assertTrue((shared.untreated_infected.nunique() == 1).all())
            self.assertEqual(raw.drop_duplicates(SCENARIO).evaluation_seed.nunique(), 16)
            self.assertFalse(raw.duplicated(CELL+['trial', 'method']).any())
            self.assertTrue((raw.infected <= raw.untreated_infected).all())
            self.assertTrue((raw.immunized <= raw.budget).all())
            self.assertTrue((raw.waves == raw.steps-1).all())
            self.assertTrue((raw.loc[raw.method == 'cib', 'alpha'] == 0).all())

    def test_sigterm_pause_flushes_partial_batch_and_restores_handler(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = self.config(root)
            original = runner.dynamic_immunization
            previous = signal.getsignal(signal.SIGTERM)

            def pause(*args, **kwargs):
                result = original(*args, **kwargs)
                os.kill(os.getpid(), signal.SIGTERM)
                return result

            with patch.object(runner, 'dynamic_immunization', side_effect=pause):
                self.quiet_run(c, output=root/'run')
            self.assertEqual(signal.getsignal(signal.SIGTERM), previous)
            self.assertEqual(len(self.read(root/'run')), 1)
            self.quiet_run(c, resume=root/'run')
            self.quiet_run(c, output=root/'fresh')
            pd.testing.assert_frame_equal(
                self.read(root/'run').drop(columns='runtime_seconds'),
                self.read(root/'fresh').drop(columns='runtime_seconds'))

    def test_abrupt_process_exit_torn_tail_and_resume_match_fresh_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = self.config(root)
            config_path = root/'config.json'
            config_path.write_text(json.dumps(c))
            script = '''
import json, os, sys
from unittest.mock import patch
from experiment import sustained_dynamic as r
original = r.dynamic_immunization
calls = 0
def crash(*args, **kwargs):
    global calls
    calls += 1
    if calls == 8:
        os._exit(91)
    return original(*args, **kwargs)
with patch.object(r, 'dynamic_immunization', side_effect=crash):
    r.run(json.load(open(sys.argv[1])), output=sys.argv[2])
'''
            process = subprocess.run([sys.executable, '-c', script, str(config_path), str(root/'run')],
                                     cwd=Path(__file__).resolve().parents[1],
                                     capture_output=True, text=True, timeout=30)
            self.assertEqual(process.returncode, 91, process.stderr)
            self.assertEqual(len(self.read(root/'run')), 4)
            with (root/'run/raw.csv').open('ab') as stream:
                stream.write(b'incomplete,last,row')
            self.quiet_run(c, resume=root/'run')
            self.quiet_run(c, output=root/'fresh')
            pd.testing.assert_frame_equal(
                self.read(root/'run').drop(columns='runtime_seconds'),
                self.read(root/'fresh').drop(columns='runtime_seconds'))
            changed = dict(c, activity_floor=.5)
            with self.assertRaisesRegex(ValueError, 'Resume manifest differs'):
                self.quiet_run(changed, resume=root/'run')

    def test_reports_preserve_pairing_and_can_be_rebuilt_after_interruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = self.config(root)
            with redirect_stdout(io.StringIO()), patch(
                    'experiment.sustained_reporting.report', side_effect=RuntimeError('report stopped')):
                with self.assertRaisesRegex(RuntimeError, 'report stopped'):
                    runner.run(c, output=root/'run')
            raw = self.read(root/'run')
            self.assertEqual(len(raw), runner.evaluation_count(c))
            with redirect_stdout(io.StringIO()), patch.object(
                    runner, 'dynamic_immunization', side_effect=AssertionError('must not rerun')):
                runner.run(c, resume=root/'run')
            self.assertTrue((root/'run/cib_vs_mig.png').is_file())
            pairs = paired_outcomes(raw)
            self.assertTrue((pairs.delta_infected == pairs.infected_cib-pairs.infected_control).all())
            summary = paired_summary(pairs)
            self.assertTrue((summary.loc[summary.depth_group == 'All', 'paired_outbreaks'] == 2).all())
            self.assertEqual(summary.activity_replicate.nunique(), 2)
            self.assertEqual(len(pd.read_csv(root/'run/untreated_scenarios.csv')), 16)
            raw.loc[raw.method == 'cib', 'evaluation_seed'] += 1
            with self.assertRaisesRegex(ValueError, 'matched evaluation scenarios'):
                paired_outcomes(raw)

    def test_output_lock_prevents_concurrent_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            c = self.config(root)
            self.quiet_run(c, output=root/'run')
            with runner._exclusive_run(root/'run'):
                with self.assertRaisesRegex(ValueError, 'already using'):
                    self.quiet_run(c, resume=root/'run')


if __name__ == '__main__':
    unittest.main()
