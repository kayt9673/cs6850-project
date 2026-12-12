"""CIB node selection under fixed, integer-valued spending schedules."""
import itertools
import math
import numpy as np

from .experiments import stream_seed
from .immunization import choose, estimate_cib

SCHEDULE_FAMILIES=('uniform','linear','exponential','initial_tail','two_pulse')


def families(config):
    selected=config.get('schedule_families',list(SCHEDULE_FAMILIES))
    if (not isinstance(selected,list) or not selected or
            any(f not in SCHEDULE_FAMILIES for f in selected) or len(set(selected))!=len(selected)):
        raise ValueError('schedule_families must be a nonempty distinct subset of the supported families')
    return tuple(f for f in SCHEDULE_FAMILIES if f in selected)


def allocation(budget, family, horizon=1, parameter=0.):
    if type(budget) is not int or budget < 0 or type(horizon) is not int or horizon < 1:
        raise ValueError('Budget must be nonnegative and horizon positive integers')
    if not math.isfinite(parameter):
        raise ValueError('Parameter must be finite')
    if family == 'immediate':
        return (budget,)
    x = np.linspace(-1.,1.,horizon) if horizon > 1 else np.array([0.])
    if family == 'uniform':
        weights = np.ones(horizon)
    elif family == 'linear':
        if abs(parameter) > 1:
            raise ValueError('Linear slope must be in [-1, 1]')
        weights = 1 + parameter*x
    elif family == 'exponential':
        log_weights = parameter*x
        weights = np.exp(log_weights-log_weights.max())
    elif family in ('initial_tail','two_pulse'):
        if horizon<2 or not 0<=parameter<=1:
            raise ValueError('Reserve schedules need horizon >= 2 and initial fraction in [0, 1]')
        weights=np.zeros(horizon)
        weights[0]=parameter
        if family=='initial_tail':
            weights[1:]=(1-parameter)/(horizon-1)
        else:
            weights[-1]=1-parameter
    else:
        raise ValueError('Unknown schedule family')
    cumulative = np.floor(budget*np.cumsum(weights)/weights.sum()+1e-10).astype(int)
    cumulative[-1] = budget
    result = tuple(int(v) for v in np.diff(np.r_[0,cumulative]))
    # Trailing zero decisions do not change a policy. Keep leading zeros: they
    # deliberately delay its first intervention.
    while len(result)>1 and result[-1]==0:
        result=result[:-1]
    return result


def schedule_id(counts):
    return 'schedule_'+'-'.join(map(str,counts))


def grid(config, budget):
    """Preserve parameter aliases while evaluating identical schedules once."""
    aliases=[]
    entries=[('immediate',1,0.)]
    entries += [('uniform',h,0.) for h in config['horizons']]
    entries += [('linear',h,s) for h,s in itertools.product(config['horizons'],config['linear_slopes'])]
    entries += [('exponential',h,k) for h,k in itertools.product(config['horizons'],config['exponential_rates'])]
    entries += [('initial_tail',h,f) for h,f in itertools.product(config['horizons'],config['initial_tail_fractions'])]
    entries += [('two_pulse',h,f) for h,f in itertools.product(config['horizons'],config['two_pulse_fractions'])]
    enabled=families(config)
    for family,horizon,parameter in entries:
        if family!='immediate' and family not in enabled:continue
        counts=allocation(budget,family,horizon,parameter)
        aliases.append(dict(budget=budget,family=family,horizon=horizon,parameter=parameter,
                            strategy=schedule_id(counts),allocation=list(counts)))
    return aliases


def distinct_schedules(config,budget):
    return {a['strategy']:a['allocation'] for a in grid(config,budget)}


def evaluate(model, activities, seeds, live, counts, planning_seed, samples):
    """Rank anew at each observed state, spending each scheduled wave's quota.

    t=0 is just before the first transmission. If the outbreak ends, later
    quotas are never spent. Even a zero-score CIB candidate is selected when a
    quota is available, matching the original CIB baseline's spending rule.
    """
    if not counts or any(type(q) is not int or q<0 for q in counts):
        raise ValueError('Allocation must contain nonnegative integer quotas')
    state=model.initial(seeds)
    blocked=set(); trace=[]
    while state.frontier:
        t=state.steps
        quota=counts[t] if t<len(counts) else 0
        spent=0
        for slot in range(quota):
            candidates=set(model.nodes)-state.infected-blocked
            if not candidates:
                break
            # Matched randomness at the same decision time/slot across schedules.
            seed=stream_seed(planning_seed,t,slot,'cib')
            scores=estimate_cib(model,candidates,blocked,state,samples=samples,seed=seed,activities=activities)
            blocked.add(choose(scores));spent+=1
        trace.append(dict(step=t,quota=quota,spent=spent,frontier=len(state.frontier)))
        state=model.step(state,blocked,live)
    return state,blocked,trace
