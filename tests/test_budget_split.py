import io
import json
import os
from pathlib import Path
import signal
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
import pandas as pd
from experiment import budget_experiment as runner
from experiment.budget_split import run_part
from experiment.budget_merge import merge,TIMINGS
from experiment.budget_policy import families,distinct_schedules
from experiment.budget_reporting import read_validated


class SplitTests(unittest.TestCase):
    def config(self,root):
        path=root/'edges.csv';path.write_text('source,target\n0,1\n1,2\n2,3\n3,4\n1,4\n')
        return dict(datasets=[dict(name='fixture',path=str(path))],seed=101,
            activities=['negative_binomial'],activity_replicates=1,activity_floor=.45,
            betas=[.7],budgets=[2,4],horizons=[2,3],linear_slopes=[-.8,.8],
            exponential_rates=[-1.,1.],initial_tail_fractions=[.25,.5,.75],two_pulse_fractions=[.25,.5,.75],
            tune_trials=2,confirm_trials=2,static_plans=1,mc_samples=2,checkpoint_rows=3)

    def parts(self,c):
        return [dict(c,schedule_families=['linear','exponential']),
                dict(c,schedule_families=['uniform','initial_tail','two_pulse'])]

    def test_split_merge_matches_unsplit_and_rejects_corruption(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);c=self.config(root);a,b=self.parts(c)
            # Plotting is covered in the existing integration tests; suppress it
            # here to exercise many merge failure paths without repeated figures.
            with patch('experiment.budget_reporting._plots'):
                run_part(a,output=root/'a');run_part(b,output=root/'b');run_part(c,output=root/'full')
                merge(root/'a',root/'b',root/'combined')
                for stage in ('tune','confirm'):
                    _,actual=read_validated(root/'combined'/stage)
                    _,expected=read_validated(root/'full'/stage)
                    pd.testing.assert_frame_equal(actual.drop(columns=TIMINGS),expected.drop(columns=TIMINGS))
                merged=json.loads((root/'combined/tune/selection.json').read_text())
                full=json.loads((root/'full/tune/selection.json').read_text())
                self.assertEqual(merged['budgets'],full['budgets'])
                # The duplicate baselines are retained once, not as extra trials.
                raw=read_validated(root/'combined/confirm')[1]
                self.assertEqual(len(raw[raw.strategy=='static_cib']),4)
                with self.assertRaises(FileExistsError):merge(root/'a',root/'b',root/'combined')
                with self.assertRaisesRegex(ValueError,'overlap'):merge(root/'a',root/'a',root/'bad')
                manifest=root/'b/confirm/manifest.json';original=manifest.read_text()
                value=json.loads(original);value['versions']['numpy']='incompatible';manifest.write_text(json.dumps(value))
                with self.assertRaisesRegex(ValueError,'versions'):merge(root/'a',root/'b',root/'bad')
                manifest.write_text(original)
                raw_path=root/'b/confirm/raw.csv';original=raw_path.read_bytes()
                frame=read_validated(root/'b/confirm')[1]
                # Alter a scientific field on a duplicated baseline.
                frame.loc[frame.strategy=='static_cib','waves']+=1
                frame.to_csv(raw_path,index=False)
                with self.assertRaisesRegex(ValueError,'Shared outcomes disagree'):merge(root/'a',root/'b',root/'bad')
                self.assertFalse((root/'bad').exists())
                raw_path.write_bytes(original)
                frame.iloc[:-1].to_csv(raw_path,index=False)
                with self.assertRaisesRegex(ValueError,'Incomplete run'):merge(root/'a',root/'b',root/'bad')
                raw_path.write_bytes(original)
                snapshot=next((root/'b/confirm').glob('activities-*.csv'))
                snapshot.write_text(snapshot.read_text()+'\n')
                with self.assertRaisesRegex(ValueError,'snapshots differ'):merge(root/'a',root/'b',root/'bad')

    def test_partition_pause_resume_and_no_confirmation_before_tuning(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);c=self.parts(self.config(root))[0];evaluate=runner.evaluate
            def pause(*args,**kwargs):
                result=evaluate(*args,**kwargs);os.kill(os.getpid(),signal.SIGTERM);return result
            with patch.object(runner,'evaluate',side_effect=pause),patch('experiment.budget_reporting._plots'):
                run_part(c,output=root/'run')
            self.assertFalse((root/'run/confirm').exists())
            with patch('experiment.budget_reporting._plots'):
                run_part(c,resume=root/'run');run_part(c,output=root/'fresh')
            for stage in ('tune','confirm'):
                actual=read_validated(root/'run'/stage)[1];expected=read_validated(root/'fresh'/stage)[1]
                pd.testing.assert_frame_equal(actual.drop(columns=TIMINGS),expected.drop(columns=TIMINGS))
            with patch.object(runner,'evaluate',side_effect=AssertionError('No replay')),patch('experiment.budget_reporting._plots'):
                run_part(c,resume=root/'run')

    def test_pause_during_confirmation_resumes_without_repeating_tuning(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()):
            root=Path(tmp);c=self.parts(self.config(root))[1];evaluate=runner.evaluate
            with patch('experiment.budget_reporting._plots'):
                runner.run(c,'tune',output=root/'run/tune')
                tuning_bytes=(root/'run/tune/raw.csv').read_bytes()
                def pause(*args,**kwargs):
                    result=evaluate(*args,**kwargs);os.kill(os.getpid(),signal.SIGTERM);return result
                with patch.object(runner,'evaluate',side_effect=pause):run_part(c,resume=root/'run')
                self.assertTrue((root/'run/confirm/raw.csv').exists())
                with self.assertRaisesRegex(ValueError,'Incomplete run'):read_validated(root/'run/confirm')
                run_part(c,resume=root/'run');run_part(c,output=root/'fresh')
            self.assertEqual((root/'run/tune/raw.csv').read_bytes(),tuning_bytes)
            actual=read_validated(root/'run/confirm')[1];expected=read_validated(root/'fresh/confirm')[1]
            pd.testing.assert_frame_equal(actual.drop(columns=TIMINGS),expected.drop(columns=TIMINGS))

    def test_partition_configs_cover_original_grid(self):
        full=json.loads(Path('configs/dynamic_budget.json').read_text())
        parts=[json.loads(Path(f'configs/dynamic_budget_{p}.json').read_text()) for p in ('a','b')]
        for c in parts:self.assertEqual({k:v for k,v in c.items() if k!='schedule_families'},full)
        for budget in full['budgets']:
            self.assertEqual(set(distinct_schedules(full,budget)),set().union(*(set(distinct_schedules(c,budget)) for c in parts)))
        for bad in [[],['linear','linear'],['unknown']]:
            with self.assertRaises(ValueError):families(dict(full,schedule_families=bad))

    def test_environment_override_records_provenance_and_keeps_validation(self):
        with tempfile.TemporaryDirectory() as tmp,redirect_stdout(io.StringIO()),patch('experiment.budget_reporting._plots'):
            root=Path(tmp);c=self.config(root);a,b=self.parts(c)
            run_part(a,output=root/'a');run_part(b,output=root/'b')
            # Represent completed runs from before the merger was updated.
            for part in ('a','b'):
                for stage in ('tune','confirm'):
                    file=root/part/stage/'manifest.json';m=json.loads(file.read_text())
                    m['code']['budget_merge.py']='original-merger-hash'
                    if part=='a':
                        m['python']='3.12.4';m['versions']['numpy']='1.26.4'
                    file.write_text(json.dumps(m))
            source_files=[p for part in ('a','b') for p in (root/part).rglob('*') if p.is_file()]
            before={p:p.read_bytes() for p in source_files}
            with self.assertRaisesRegex(ValueError,'Incompatible versions'):
                merge(root/'a',root/'b',root/'strict')
            self.assertFalse((root/'strict').exists())
            merge(root/'a',root/'b',root/'combined',allow_environment_differences=True)
            audit=json.loads((root/'combined/merge_provenance.json').read_text())
            self.assertTrue(audit['allow_environment_differences'])
            self.assertEqual(len(audit['environment_differences']),2)
            self.assertEqual(audit['sources'][0]['environments']['tune']['python'],'3.12.4')
            self.assertEqual(audit['sources'][0]['environments']['confirm']['versions']['numpy'],'1.26.4')
            self.assertEqual(audit['sources'][1]['environments']['tune'],audit['analysis_environment'])
            self.assertTrue(all(v>0 for v in audit['shared_evaluations_checked'].values()))
            self.assertIn('does not establish',(root/'combined/MERGE_NOTES.md').read_text())
            self.assertEqual(before,{p:p.read_bytes() for p in source_files})
            for stage in ('tune','confirm'):
                m,_=read_validated(root/'combined'/stage)
                self.assertEqual(m['artifact_role'],'merged_analysis')
                self.assertEqual(m['merge_audit']['analysis_environment'],audit['analysis_environment'])
            # The override must never bypass source-code, data, coverage,
            # frozen-selection, snapshot, or shared-outcome validation.
            def reject(file,change,pattern):
                original=file.read_bytes()
                try:
                    change(file)
                    with self.assertRaisesRegex(ValueError,pattern):
                        merge(root/'a',root/'b',root/'bad',allow_environment_differences=True)
                    self.assertFalse((root/'bad').exists())
                finally:file.write_bytes(original)
            def edit_manifest(file,key,subkey):
                m=json.loads(file.read_text());m[key][subkey]='changed';file.write_text(json.dumps(m))
            reject(root/'b/confirm/manifest.json',lambda f:edit_manifest(f,'code','diffusion.py'),'source code')
            reject(root/'b/confirm/manifest.json',lambda f:edit_manifest(f,'inputs',str(root/'edges.csv')),'inputs')
            def edit_rows(file,truncate=False):
                raw=read_validated(file.parent)[1]
                if truncate:raw=raw.iloc[:-1]
                else:raw.loc[raw.strategy=='static_cib','waves']+=1
                raw.to_csv(file,index=False)
            reject(root/'b/confirm/raw.csv',edit_rows,'Shared outcomes disagree')
            reject(root/'b/confirm/raw.csv',lambda f:edit_rows(f,True),'Incomplete run')
            reject(root/'b/tune/raw.csv',lambda f:f.write_bytes(f.read_bytes()+b'\n'),'changed after selection')
            snapshot=next((root/'b/confirm').glob('activities-*.csv'))
            reject(snapshot,lambda f:f.write_bytes(f.read_bytes()+b'\n'),'snapshots differ')
            # Even identical changes to BOTH source manifests cannot allow a
            # different simulation implementation from the analysis checkout.
            for part in ('a','b'):
                for stage in ('tune','confirm'):
                    edit_manifest(root/part/stage/'manifest.json','code','diffusion.py')
            with self.assertRaisesRegex(ValueError,'simulation/reporting code'):
                merge(root/'a',root/'b',root/'bad',allow_environment_differences=True)


if __name__=='__main__':unittest.main()
