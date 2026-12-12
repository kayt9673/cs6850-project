"""Allocation schedules with identical observed states and total budget caps."""
import math
import numpy as np

from .diffusion import node_key
from .immunization import choose, estimate_cib, modified_immunization_gain, validate_budget


def next_wave_risk(model, state, blocked, probabilities=None):
    """Exact expected number of new infections in the next IC wave.

    Uses transmission probabilities and observed state only, never live edges.
    """
    probabilities = (dict(zip(model.arcs, model.probabilities))
                     if probabilities is None else probabilities)
    exposed = {v for u in state.frontier for v in model.graph.neighbors(u)}
    susceptible = exposed - state.infected - set(blocked)
    return math.fsum(1 - math.prod(1 - probabilities[(u, v)]
                                 for u in model.graph.neighbors(v) if u in state.frontier)
                     for v in sorted(susceptible, key=node_key))


def choose_node(model, activities, state, blocked, ranking, rng, samples):
    candidates = set(model.nodes) - state.infected - blocked
    if ranking == 'mig':
        candidates &= {v for u in state.frontier for v in model.graph.neighbors(u)}
    if not candidates:
        return None
    if ranking == 'mig':
        scores = modified_immunization_gain(model, candidates, state, blocked)
        if max(scores.values()) <= 0:
            return None
    elif ranking == 'cib':
        scores = estimate_cib(model, candidates, blocked, state, samples=samples,
                              seed=int(rng.integers(2**63)), activities=activities)
    else:
        raise ValueError('ranking must be cib or mig')
    return choose(scores)


def evaluate(model, activities, seeds, live, budget, ranking, allocation,
             planning_seed, samples=300, risk_target=None):
    """One-per-wave, initial-only, or adaptive spending with a shared ranker.

    Adaptive spending continues while E[next infections] exceeds risk_target;
    it can spend zero through all remaining units before each wave. No futures
    are passed to the allocation or ranking calculation.
    """
    validate_budget(budget)
    if allocation not in ('one', 'upfront', 'adaptive') or ranking not in ('cib', 'mig'):
        raise ValueError('Unknown allocation or ranking')
    if type(samples) is not int or samples < 1:
        raise ValueError('samples must be a positive integer')
    if allocation == 'adaptive' and (risk_target is None or
            not math.isfinite(risk_target) or risk_target < 0):
        raise ValueError('Adaptive risk_target must be finite and nonnegative')
    state = model.initial(seeds)
    blocked, trace = set(), []
    rng = np.random.default_rng(planning_seed)
    probabilities = dict(zip(model.arcs, model.probabilities))
    while state.frontier:
        before = next_wave_risk(model, state, blocked, probabilities)
        remaining = budget - len(blocked)
        quota = min(1, remaining) if allocation == 'one' else remaining
        if allocation == 'upfront' and state.steps > 0:
            quota = 0
        spent = 0
        for _ in range(quota):
            if allocation == 'adaptive' and next_wave_risk(
                    model, state, blocked, probabilities) <= risk_target:
                break
            selected = choose_node(model, activities, state, blocked, ranking, rng, samples)
            if selected is None:
                break
            blocked.add(selected)
            spent += 1
        after = next_wave_risk(model, state, blocked, probabilities)
        # One small trace per output row, not a separate checkpoint history.
        trace.append(dict(step=state.steps, frontier=len(state.frontier), spent=spent,
                          remaining=budget-len(blocked), risk_before=before, risk_after=after))
        state = model.step(state, blocked, live)
    return state, blocked, trace


def variants(config):
    """Stable row order and unambiguous labels for controls and sensitivities."""
    result = []
    for ranking in config['rankings']:
        result.extend([(ranking, 'one', None, f'{ranking}_one'),
                       (ranking, 'upfront', None, f'{ranking}_upfront')])
        for target in config['risk_targets']:
            result.append((ranking, 'adaptive', target, f'{ranking}_adaptive_{target:g}'))
    return result
