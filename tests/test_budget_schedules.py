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
import pandas as pd

from experiment.budget_policy import allocation,distinct_schedules,evaluate,grid,SCHEDULE_FAMILIES
from experiment import budget_experiment as runner
from experiment.budget_reporting import SEEDS,select_schedules
from experiment.diffusion import CascadeModel


class ScheduleTests(unittest.TestCase):
    def test_integer_budgets_monotone_shapes_and_alias_deduplication(self):
        c=json.loads(Path('configs/dynamic_budget.json').read_text())
        for b in c['budgets']:
            for alias in grid(c,b):
                a=alias['allocation'];self.assertEqual(sum(a),b);self.assertTrue(all(type(v)is int and v>=0 for v in a))
            self.assertLessEqual(len(distinct_schedules(c,b)),len(grid(c,b)))
        self.assertEqual(allocation(12,'immediate'),(12,))
        self.assertEqual(allocation(12,'uniform',4),(3,3,3,3))
        front=allocation(100,'exponential',6,-2.)
        back=allocation(100,'exponential',6,2.)
        self.assertGreater(front[0],front[-1]);self.assertLess(back[0],back[-1])
        with self.assertRaises(ValueError):allocation(4,'linear',3,2.)

    def test_initial_batch_and_reserve_timing(self):
        self.assertEqual(allocation(12,'initial_tail',4,.5),(6,2,2,2))
        self.assertEqual(allocation(12,'two_pulse',4,.5),(6,0,0,6))
        self.assertEqual(allocation(12,'two_pulse',4,.25),(3,0,0,9))
        self.assertEqual(allocation(12,'two_pulse',4,.75),(9,0,0,3))
        # Rounding respects the cap; a late reserve never moves to an early slot.
        self.assertEqual(allocation(2,'two_pulse',6,.25),(0,0,0,0,0,2))
        self.assertEqual(allocation(4,'initial_tail',4,1.),(4,))
        with self.assertRaises(ValueError):allocation(4,'two_pulse',1,.5)
        with self.assertRaises(ValueError):allocation(4,'initial_tail',4,1.1)
        g=nx.star_graph(5);a=dict.fromkeys(g,1.);m=CascadeModel(g,a,1.)
        _,protected,trace=evaluate(m,a,{0},set(),allocation(4,'two_pulse',3,.5),1,3)
        self.assertEqual(len(protected),2) # no spending the reserve after extinction
        self.assertEqual(len(trace),1)

    def test_scheduled_quota_and_early_extinction(self):
        g=nx.star_graph(5);a=dict.fromkeys(g,1.);m=CascadeModel(g,a,1.)
        final,protected,trace=evaluate(m,a,{0},set(),[2,3],1,5)
        self.assertEqual(len(protected),2);self.assertEqual(len(trace),1)
        self.assertEqual(final.infected,{0})
        # A waiting policy does not spend after an outbreak has already ended.
        _,protected,trace=evaluate(m,a,{0},set(),[0,5],1,5)
        self.assertFalse(protected)
        # Immediate and a one-step schedule coincide and can contain the seed.
        final,protected,trace=evaluate(m,a,{0},set(m.arcs),[5],1,5)
        self.assertEqual(final.infected,{0});self.assertEqual(len(protected),5)

    def config(self,root):
        edges=root/'edges.csv';edges.write_text('source,target\n0,1\n1,2\n2,3\n3,4\n1,4\n')
        return dict(datasets=[dict(name='fixture',path=str(edges))],seed=100,activities=['negative_binomial'],
            activity_replicates=1,activity_floor=.45,betas=[.7],budgets=[2],horizons=[2,3],
            linear_slopes=[-.8,.8],exponential_rates=[-1.,1.],initial_tail_fractions=[.25,.5,.75],
            two_pulse_fractions=[.25,.5,.75],tune_trials=4,confirm_trials=4,
            static_plans=2,mc_samples=3,checkpoint_rows=3)

    def read(self,path):
        return pd.read_csv(path/'raw.csv',dtype={k:'uint64' for k in SEEDS},float_precision='round_trip')

    def test_tune_confirm_freezes_selection_and_uses_fresh_trials_and_plans(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);c=self.config(root)
            runner.run(c,'tune',output=root/'tune')
            runner.run(c,'confirm',output=root/'confirm',selection_path=root/'tune/selection.json')
            tune=self.read(root/'tune');confirm=self.read(root/'confirm')
            self.assertFalse(set(tune.evaluation_seed)&set(confirm.evaluation_seed))
            self.assertFalse(set(tune.planning_seed)&set(confirm.planning_seed))
            self.assertEqual(tune.activity_seed.unique().tolist(),confirm.activity_seed.unique().tolist())
            static=tune[tune['mode']=='static']
            self.assertEqual(static.planning_seed.nunique(),2)
            self.assertTrue((static.immunized==2).all())
            self.assertTrue((confirm[confirm['mode']=='dynamic'].infected>=1).all())
            chosen=json.loads((root/'tune/selection.json').read_text())
            self.assertEqual(set(chosen['budgets']['2']['families']),set(SCHEDULE_FAMILIES))
            self.assertEqual(chosen['budgets'],select_schedules(tune,c))
            with self.assertRaisesRegex(ValueError,'tuning data only'):select_schedules(confirm,c)
            pair=pd.read_csv(root/'confirm/paired_summary.csv')
            self.assertTrue((pair.loc[pair.control=='static_cib','independent_units']==2).all())
            self.assertTrue((pair.loc[pair.control!='static_cib','independent_units']==4).all())
            self.assertTrue((root/'confirm/performance.png').exists())
            # Changed tuning evidence cannot be silently consumed on confirmation.
            with (root/'tune/raw.csv').open('a') as f:f.write('\n')
            with self.assertRaisesRegex(ValueError,'changed after selection'):
                runner.run(c,'confirm',output=root/'bad',selection_path=root/'tune/selection.json')

    def test_graceful_pause_and_resume_match_fresh(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);c=self.config(root);original=runner.evaluate
            def pause(*args,**kwargs):
                result=original(*args,**kwargs);os.kill(os.getpid(),signal.SIGTERM);return result
            with patch.object(runner,'evaluate',side_effect=pause):runner.run(c,'tune',output=root/'run')
            self.assertEqual(len(self.read(root/'run')),2) # static plus first scheduled policy
            runner.run(c,'tune',resume=root/'run');runner.run(c,'tune',output=root/'fresh')
            unstable=['runtime_seconds','planning_seconds','actual_planning_seconds']
            pd.testing.assert_frame_equal(self.read(root/'run').drop(columns=unstable),self.read(root/'fresh').drop(columns=unstable))
            with patch.object(runner,'evaluate',side_effect=AssertionError('must not replay')):
                runner.run(c,'tune',resume=root/'run')

    def test_forced_process_exit_and_torn_tail(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);c=self.config(root);(root/'c.json').write_text(json.dumps(c))
            script='''
import json,os,sys
from unittest.mock import patch
from experiment import budget_experiment as r
original=r.evaluate
calls=0
def crash(*args,**kwargs):
 global calls
 calls+=1
 if calls==5:os._exit(91)
 return original(*args,**kwargs)
with patch.object(r,'evaluate',side_effect=crash):r.run(json.load(open(sys.argv[1])),'tune',output=sys.argv[2])
'''
            result=subprocess.run([sys.executable,'-c',script,str(root/'c.json'),str(root/'run')],capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,91,result.stderr)
            with (root/'run/raw.csv').open('ab') as f:f.write(b'4,broken,"tail')
            runner.run(c,'tune',resume=root/'run');runner.run(c,'tune',output=root/'fresh')
            unstable=['runtime_seconds','planning_seconds','actual_planning_seconds']
            pd.testing.assert_frame_equal(self.read(root/'run').drop(columns=unstable),self.read(root/'fresh').drop(columns=unstable))


if __name__=='__main__':unittest.main()
