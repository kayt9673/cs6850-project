"""Cheap untreated calibration with a separate RNG stream; never selects trials."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .budget_experiment import validate
from .diffusion import CascadeModel
from .experiments import stream_seed
from .immunization import sample_seeds
from .network import generate_activities, load_dataset


def check(config, trials=200):
    validate(config)
    if type(trials) is not int or trials < 1:
        raise ValueError('trials must be a positive integer')
    rows = []
    for spec in config['datasets']:
        graph = load_dataset(spec)
        name = spec.get('name', Path(spec['path']).stem)
        for distribution in config['activities']:
            for replicate in range(config['activity_replicates']):
                activity_seed = stream_seed(config['seed'],name,distribution,replicate,'activities')
                for floor in config['activity_floors']:
                    activities = generate_activities(graph,distribution,np.random.default_rng(activity_seed),floor)
                    for beta in config['betas']:
                        model = CascadeModel(graph,activities,beta)
                        for trial in range(trials):
                            seed = stream_seed(config['seed'],name,distribution,replicate,floor,beta,
                                               trial,'spread-calibration')
                            rng = np.random.default_rng(seed)
                            sources = sample_seeds(model,rng,config['seed_count'],config['seed_distribution'],activities)
                            state = model.finish(model.initial(sources),(),model.scenario(rng))
                            rows.append(dict(network=name,activity=distribution,activity_replicate=replicate,
                                activity_floor=floor,beta=beta,trial=trial,infected=len(state.infected),
                                waves=max(0,state.steps-1)))
    return pd.DataFrame(rows)


def summarize(raw):
    return raw.groupby(['network','activity_floor','beta']).agg(
        scenarios=('trial','size'),spreading=('waves',lambda x:(x>=1).mean()),
        four_plus_waves=('waves',lambda x:(x>=4).mean()),
        ten_plus_waves=('waves',lambda x:(x>=10).mean()),
        mean_infected=('infected','mean'),max_waves=('waves','max')).reset_index()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True)
    parser.add_argument('--trials',type=int,default=200)
    parser.add_argument('--output',required=True,help='New calibration folder')
    args = parser.parse_args()
    config = json.loads(Path(args.config).read_text())
    destination = Path(args.output)
    destination.mkdir(parents=True,exist_ok=False)
    data = check(config,args.trials)
    data.to_csv(destination/'untreated.csv',index=False)
    summary = summarize(data)
    summary.to_csv(destination/'summary.csv',index=False)
    (destination/'config.json').write_text(json.dumps(config,indent=2)+'\n')
    print(summary.to_string(index=False))
