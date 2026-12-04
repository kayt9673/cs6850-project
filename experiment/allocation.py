"""Policies responding to a known infection: immediate or adaptive allocation."""
from time import perf_counter

import numpy as np

from .diffusion import node_key
from .immunization import choose, estimate_cib, modified_immunization_gain, validate_budget


METHODS = ('upfront_cib', 'adaptive_cib', 'adaptive_mig', 'upfront_ar')
OPTIONAL_METHODS = ('delayed_cib',)


def cib_choice(model, activities, state, blocked, rng, samples):
    candidates = set(model.nodes) - state.infected - blocked
    if not candidates:
        return None
    scores = estimate_cib(model, candidates, blocked, state, samples=samples,
                          seed=int(rng.integers(2**63)), activities=activities)
    return choose(scores)


class InitialPlan:
    """Greedy CIB prefixes at one fixed observed state, independent of future edges.

    Extending a prefix is identical to recomputing that budget from the same seed.
    Only this outbreak's plan is cached; no plan is shared across outbreak seeds.
    """

    def __init__(self, model, activities, state, seed, samples):
        self.model, self.activities, self.state = model, activities, state.copy()
        self.rng = np.random.default_rng(seed)
        self.samples = samples
        self.nodes, self.costs = [], []

    def extend(self, budget):
        validate_budget(budget)
        if budget > len(self.model.nodes)-len(self.state.infected):
            raise ValueError('Budget exceeds susceptible population')
        while len(self.nodes) < budget:
            began = perf_counter()
            node = cib_choice(self.model, self.activities, self.state,
                              set(self.nodes), self.rng, self.samples)
            self.nodes.append(node)
            self.costs.append(perf_counter()-began)
        return self.nodes[:budget]


def evaluate_policy(model, activities, initial, live, budget, method, planning_seed,
                    samples, ar, per_step=1, mig_threshold=0., initial_plan=None):
    """Return final state, applied nodes, and standalone initial planning cost.

    The realized live-edge future is used only to advance infection. It is never
    supplied to CIB or MIG scoring or to the initial planner.
    """
    validate_budget(budget, per_step)
    if method not in METHODS + OPTIONAL_METHODS:
        raise ValueError('Unknown allocation policy')
    if budget > len(model.nodes)-len(initial.infected):
        raise ValueError('Budget exceeds susceptible population')
    state = initial.copy()
    blocked = set()
    plan_cost = 0.
    if method in ('upfront_cib', 'delayed_cib'):
        plan = initial_plan or InitialPlan(model, activities, initial, planning_seed, samples)
        ordered = plan.extend(budget)
        plan_cost = sum(plan.costs[:budget])
        if method == 'upfront_cib':
            blocked = set(ordered)
            return model.finish(state, blocked, live), blocked, plan_cost
    elif method == 'upfront_ar':
        candidates = set(model.nodes)-initial.infected
        blocked = set(sorted(candidates, key=lambda v: (-ar[v], node_key(v)))[:budget])
        return model.finish(state, blocked, live), blocked, plan_cost

    rng = np.random.default_rng(planning_seed)
    planned_index = 0
    while state.frontier:
        for _ in range(min(per_step, budget-len(blocked))):
            if method == 'delayed_cib':
                if planned_index == len(ordered):
                    break
                node = ordered[planned_index]
                planned_index += 1
                # The scheduled opportunity is lost if its target was infected.
                if node not in state.infected:
                    blocked.add(node)
                continue
            candidates = set(model.nodes)-state.infected-blocked
            if not candidates:
                break
            if method == 'adaptive_mig':
                candidates &= {v for u in state.frontier for v in model.graph.neighbors(u)}
                if not candidates:
                    break
                scores = modified_immunization_gain(model, candidates, state, blocked)
                if max(scores.values()) <= mig_threshold:
                    break
                node = choose(scores)
            else:
                node = cib_choice(model, activities, state, blocked, rng, samples)
            blocked.add(node)
        state = model.step(state, blocked, live)
    return state, blocked, plan_cost


def containment_check(model, initial, live, budget):
    """Feasible known-seed cut, separate from every heuristic policy."""
    neighbors = {v for u in initial.frontier for v in model.graph.neighbors(u)}-initial.infected
    if len(neighbors) > budget:
        return False, None
    final = model.finish(initial, neighbors, live)
    if final.infected != initial.infected:
        raise AssertionError('Immediate neighborhood containment failed')
    return True, len(final.infected)
