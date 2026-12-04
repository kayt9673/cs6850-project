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

import networkx as nx
import numpy as np
import pandas as pd

from experiment import adaptive_upfront as runner
from experiment import allocation
from experiment.allocation import InitialPlan, evaluate_policy, containment_check
from experiment.allocation_reporting import SCENARIO, CELL, SEEDS, paired_outcomes, paired_summary
from experiment.diffusion import CascadeModel
from experiment.immunization import estimate_cib, modified_immunization_gain
from experiment.ranking import calculate_ar


class AllocationTests(unittest.TestCase):
    def fixture(self):
        graph = nx.path_graph(6)
        activities = dict.fromkeys(graph, 1.)
        model = CascadeModel(graph, activities, 1.)
        return model, activities, calculate_ar(graph, activities)

    def config(self, root):
        edges = root/'edges.csv'
        edges.write_text('source,target\n0,1\n1,2\n2,3\n3,4\n4,5\n1,4\n')
        return dict(datasets=[dict(name='fixture', path=str(edges))], seed=742,
                    activities=['exponential', 'negative_binomial'], activity_replicates=2,
                    activity_floor=.45, betas=[.5, 1.], budgets=[1,2,5],
                    methods=list(allocation.METHODS), mc_samples=3, trials=2,
                    per_step=1, mig_threshold=0., checkpoint_rows=5)

    def read(self, folder):
        return pd.read_csv(folder/'raw.csv', dtype={**{k:'uint64' for k in SEEDS},'initial_seed':str},
                          float_precision='round_trip')

    def quiet_run(self, c, **kwargs):
        with redirect_stdout(io.StringIO()), patch('experiment.allocation_reporting.report'):
            return runner.run(c, **kwargs)

    def compare_results(self, a, b):
        timings = ['runtime_seconds', 'compute_seconds', 'initial_planning_seconds']
        pd.testing.assert_frame_equal(self.read(a).drop(columns=timings),
                                      self.read(b).drop(columns=timings))

    def test_known_seed_plan_prefixes_and_no_future_access(self):
        model, activities, ar = self.fixture()
        initial = model.initial([0])
        plan = InitialPlan(model, activities, initial, 33, 5)
        self.assertEqual(plan.extend(1), [1])
        self.assertEqual(plan.extend(3), InitialPlan(model, activities, initial, 33, 5).extend(3))
        self.assertNotIn(0, plan.nodes)
        self.assertEqual(initial, model.initial([0]))
        original = allocation.estimate_cib
        seen = []

        def spy(*args, **kwargs):
            self.assertNotIn('scenario', kwargs)
            self.assertEqual(len(args), 4)
            seen.append(args[3].copy())
            return original(*args, **kwargs)

        with patch.object(allocation, 'estimate_cib', side_effect=spy):
            state, protected, _ = evaluate_policy(model, activities, initial, set(model.arcs),
                2, 'upfront_cib', 33, 5, ar)
        self.assertTrue(all(s.infected == {0} and s.steps == 0 for s in seen))
        self.assertEqual(state.infected, {0})
        self.assertEqual(len(protected), 2)

    def test_single_budget_identity_across_random_futures(self):
        graph = nx.cycle_graph(8)
        activities = dict.fromkeys(graph, .8)
        model = CascadeModel(graph, activities, .7)
        ar = calculate_ar(graph, activities)
        for seed in range(8):
            initial = model.initial([seed])
            live = model.scenario(np.random.default_rng(seed))
            a = evaluate_policy(model, activities, initial, live, 1, 'upfront_cib', 17, 10, ar)
            b = evaluate_policy(model, activities, initial, live, 1, 'adaptive_cib', 17, 10, ar)
            self.assertEqual(a[:2], b[:2])

    def test_containment_and_delayed_cost(self):
        graph = nx.star_graph(4)
        a = dict.fromkeys(graph, 1.)
        m = CascadeModel(graph, a, 1.)
        initial, live = m.initial([0]), set(m.arcs)
        ar = calculate_ar(graph, a)
        self.assertEqual(containment_check(m, initial, live, 3), (False, None))
        self.assertEqual(containment_check(m, initial, live, 4), (True, 1))
        immediate = evaluate_policy(m, a, initial, live, 4, 'upfront_cib', 3, 3, ar)
        delayed = evaluate_policy(m, a, initial, live, 4, 'delayed_cib', 3, 3, ar)
        self.assertEqual(immediate[0].infected, {0})
        self.assertEqual(len(immediate[1]), 4)
        self.assertEqual(len(delayed[0].infected), 4)
        self.assertEqual(len(delayed[1]), 1)
        self.assertNotIn(0, immediate[1])

    def test_mig_port_and_exact_cib_shortcut(self):
        graph = nx.Graph([(0,1), (0,2), (1,2)])
        m = CascadeModel(graph, dict.fromkeys(graph, 1.), .5)
        self.assertAlmostEqual(modified_immunization_gain(m, [1], m.initial([0]))[1], .125)
        model, activities, ar = self.fixture()
        state, protected, _ = evaluate_policy(model, activities, model.initial([0]), set(model.arcs),
                                              2, 'adaptive_mig', 2, 3, ar)
        self.assertEqual(protected, {1})
        self.assertEqual(state.infected, {0})
        with patch.object(model, 'scenario', return_value={(0,1)}):
            scores = estimate_cib(model, [1,2,3], state=model.initial([0]), samples=3)
        self.assertEqual(scores, {1:1.,2:0.,3:0.})

    def test_design_pairing_reporting_and_complete_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); c=self.config(root)
            c['methods'].append('delayed_cib')
            with redirect_stdout(io.StringIO()), patch('experiment.allocation_reporting.report',
                                                       side_effect=RuntimeError('report interruption')):
                with self.assertRaisesRegex(RuntimeError, 'report interruption'):
                    runner.run(c, output=root/'run')
            raw = self.read(root/'run')
            self.assertEqual(len(raw), runner.evaluation_count(c))
            self.assertFalse(raw.duplicated(CELL+['trial','method']).any())
            self.assertEqual(raw.activity_seed.nunique(), 4)
            self.assertTrue((raw.groupby(SCENARIO).evaluation_seed.nunique()==1).all())
            self.assertTrue((raw.groupby(SCENARIO).planning_seed.nunique()==1).all())
            self.assertEqual(raw.drop_duplicates(SCENARIO).evaluation_seed.nunique(), 16)
            self.assertTrue((raw.infected <= raw.untreated_infected).all())
            pairs=paired_outcomes(raw)
            self.assertIn('delayed_cib', set(pairs.treatment))
            summary=paired_summary(pairs)
            self.assertTrue((summary.loc[summary.subgroup=='All','paired_outbreaks']==2).all())
            self.assertTrue(np.allclose(pairs.delta_pp, 100*pairs.delta_infected/6))
            with redirect_stdout(io.StringIO()), patch.object(runner, 'evaluate_policy',
                                                              side_effect=AssertionError('must not rerun')):
                runner.run(c, resume=root/'run')
            self.assertTrue((root/'run/crossover-realizations-0.png').exists())
            self.assertEqual(len(pd.read_csv(root/'run/untreated_scenarios.csv')),16)
            raw.loc[raw.method=='adaptive_cib','evaluation_seed']+=1
            with self.assertRaisesRegex(ValueError,'evaluation_seed'):
                paired_outcomes(raw)

    def test_graceful_pause_mid_scenario_and_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); c=self.config(root)
            original=runner.evaluate_policy
            calls=0
            before=signal.getsignal(signal.SIGTERM)

            def pause(*args,**kwargs):
                nonlocal calls
                calls+=1
                result=original(*args,**kwargs)
                if calls==7:
                    os.kill(os.getpid(),signal.SIGTERM)
                return result

            with patch.object(runner,'evaluate_policy',side_effect=pause):
                self.quiet_run(c,output=root/'run')
            self.assertEqual(len(self.read(root/'run')),7)
            self.assertEqual(signal.getsignal(signal.SIGTERM),before)
            self.quiet_run(c,resume=root/'run')
            self.quiet_run(c,output=root/'fresh')
            self.compare_results(root/'run',root/'fresh')
            with self.assertRaisesRegex(ValueError,'Resume manifest differs'):
                self.quiet_run(dict(c,mc_samples=4),resume=root/'run')

    def test_abrupt_exit_partial_batch_torn_tail_and_lock_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);c=self.config(root)
            (root/'config.json').write_text(json.dumps(c))
            script='''
import json, os, sys
from unittest.mock import patch
from experiment import adaptive_upfront as r
original=r.evaluate_policy
calls=0
def crash(*args,**kwargs):
    global calls
    calls+=1
    if calls==8:
        os._exit(91)
    return original(*args,**kwargs)
with patch.object(r,'evaluate_policy',side_effect=crash):
    r.run(json.load(open(sys.argv[1])),output=sys.argv[2])
'''
            child=subprocess.run([sys.executable,'-c',script,str(root/'config.json'),str(root/'run')],
                cwd=Path(__file__).resolve().parents[1],capture_output=True,text=True,timeout=30)
            self.assertEqual(child.returncode,91,child.stderr)
            self.assertEqual(len(self.read(root/'run')),5)
            with (root/'run/raw.csv').open('ab') as f:
                f.write(b'incomplete,record')
            self.quiet_run(c,resume=root/'run')
            self.quiet_run(c,output=root/'fresh')
            self.compare_results(root/'run',root/'fresh')
            with runner._exclusive_run(root/'run'):
                with self.assertRaisesRegex(ValueError,'already using'):
                    self.quiet_run(c,resume=root/'run')

    def test_config_preflight_rejects_impossible_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);c=self.config(root)
            c['budgets']=[6]
            with self.assertRaisesRegex(ValueError,'susceptible population'):
                self.quiet_run(c,output=root/'run')
            self.assertFalse((root/'run').exists())


if __name__=='__main__':
    unittest.main()
