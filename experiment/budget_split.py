"""Run one family partition through tuning and confirmation, with resume support."""
import argparse
import json
from pathlib import Path
from .budget_experiment import run,validate
from .budget_policy import families


def run_part(config,output=None,resume=None):
    validate(config)
    if (output is None)==(resume is None):raise ValueError('Choose output or resume')
    root=Path(resume or output)
    if output is not None:root.mkdir(parents=True,exist_ok=False)
    if not root.is_dir():raise FileNotFoundError(root)
    print(f'Family partition: {", ".join(families(config))}',flush=True)
    for stage in ('tune','confirm'):
        destination=root/stage
        selection=root/'tune/selection.json' if stage=='confirm' else None
        run(config,stage,output=None if destination.exists() else destination,
            resume=destination if destination.exists() else None,selection_path=selection)
        if stage=='tune' and not (destination/'selection.json').exists():
            print('Tuning paused; confirmation has not started. Resume this partition to continue.',flush=True)
            return root
    return root


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--output');group.add_argument('--resume')
    a=p.parse_args()
    run_part(json.loads(Path(a.config).read_text()),a.output,a.resume)
