"""Imitation warm-start (nearest expert) + REINFORCE with return-to-go advantages.

Training seeds stay in [0, 100000); validation in [100000, 200000); evaluation
seeds (>= 200000) are never used here.
"""
import argparse
from copy import deepcopy
import json
import math
import random
import time

import numpy as np
import torch
import torch.nn.functional as F

from .baselines import nearest
from .policy import Policy
from .simulator import FEATURE_DIM, City, generate_city


VALIDATION_START = 100_000
EVALUATION_START = 200_000


def _rollout_events(city: City, choose):
    """Roll out `choose`, returning (total_cost, [(is_decision, reward), ...])."""
    events = []
    while not city.done:
        decision = len(city.actions) > 1
        events.append((decision, city.step(choose(city))))
    return city.metrics()["cost"], events


def _suffix_costs(events) -> list[float]:
    """Cost-to-go at each multi-action decision (forced steps included)."""
    suffix = []
    running = 0.0
    for is_decision, reward in reversed(events):
        running -= reward
        if is_decision:
            suffix.append(running)
    return suffix[::-1]


@torch.inference_mode()
def _greedy_rollout(policy: Policy, scenario: dict):
    policy.eval()
    return _rollout_events(City(scenario), policy.choose)


def _greedy_cost(policy: Policy, scenario: dict) -> float:
    return _greedy_rollout(policy, scenario)[0]


def _sample_rollout(policy: Policy, scenario: dict):
    policy.train()
    city = City(scenario)
    log_probs, entropies, events = [], [], []
    while not city.done:
        actions = city.actions
        if len(actions) == 1:
            events.append((False, city.step(actions[0])))
            continue
        distribution = torch.distributions.Categorical(
            logits=policy(torch.as_tensor(city.features(), dtype=torch.float32))
        )
        index = distribution.sample()
        log_probs.append(distribution.log_prob(index))
        entropies.append(distribution.entropy())
        events.append((True, city.step(actions[int(index)])))
    return city.metrics()["cost"], log_probs, entropies, _suffix_costs(events)


def _expert_transitions(scenario: dict):
    """(features, expert index) pairs from a nearest-expert rollout on released info only."""
    city = City(scenario)
    transitions = []
    while not city.done:
        actions = city.actions
        expert = nearest(city)
        if len(actions) > 1:
            transitions.append(
                (torch.as_tensor(city.features(), dtype=torch.float32), actions.index(expert))
            )
        city.step(expert)
    return transitions


def _imitate(policy: Policy, scenarios, epochs: int, lr: float):
    """Behavior-clone the nearest expert; returns (final_loss, optimizer_updates)."""
    policy.train()
    optimizer = torch.optim.Adam(policy.parameters(), lr=lr)
    updates = 0
    final_loss = float("nan")
    chunk = 16
    for _ in range(epochs):
        losses = []
        for start in range(0, len(scenarios), chunk):
            chunk_losses = []
            for scenario in scenarios[start:start + chunk]:
                for features, target in _expert_transitions(scenario):
                    chunk_losses.append(F.cross_entropy(policy(features), torch.tensor(target)))
            if not chunk_losses:
                continue
            loss = torch.stack(chunk_losses).mean()
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), max_norm=1.0, error_if_nonfinite=True)
            optimizer.step()
            updates += 1
            final_loss = float(loss.detach())
            losses.append(final_loss)
    return final_loss, updates


def _validation_cost(policy: Policy, scenarios) -> float:
    return sum(_greedy_cost(policy, scenario) for scenario in scenarios) / len(scenarios)


class _Sampler:
    """Deterministic scenario sizes; curriculum varies jobs/trucks within the given maxima."""

    def __init__(self, seed, jobs, trucks, curriculum):
        self.rng = random.Random(seed + 999_983)
        self.jobs = [j for j in (6, 8, 10, 12) if j <= jobs] or [jobs] if curriculum else [jobs]
        self.trucks = [t for t in (1, 2, 3) if t <= trucks] or [trucks] if curriculum else [trucks]

    def scenario(self, seed):
        return generate_city(seed, jobs=self.rng.choice(self.jobs), trucks=self.rng.choice(self.trucks))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--episodes", type=int, default=128)
    parser.add_argument("--jobs", type=int, default=12)
    parser.add_argument("--trucks", type=int, default=2)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--output", default="data/routing/policy.pt")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--learning-rate", type=float, default=0.001)
    parser.add_argument("--validation-cities", type=int, default=8)
    parser.add_argument("--validation-every", type=int, default=32)
    parser.add_argument("--imitation-episodes", type=int, default=0)
    parser.add_argument("--imitation-epochs", type=int, default=3)
    parser.add_argument("--imitation-learning-rate", type=float, default=0.003)
    parser.add_argument("--entropy", type=float, default=0.01)
    parser.add_argument("--curriculum", action="store_true")
    args = parser.parse_args(argv)
    if min(args.episodes, args.jobs, args.trucks, args.batch_size,
           args.validation_cities, args.validation_every, args.imitation_epochs) < 1:
        parser.error("Episode, city, batch, and validation counts must be positive")
    if args.imitation_episodes < 0:
        parser.error("--imitation-episodes must be >= 0")
    for name, value in (("--learning-rate", args.learning_rate),
                        ("--imitation-learning-rate", args.imitation_learning_rate)):
        if not math.isfinite(value) or value <= 0:
            parser.error(f"{name} must be finite and positive")
    if not math.isfinite(args.entropy) or args.entropy < 0:
        parser.error("--entropy must be finite and >= 0")
    train_stop = args.seed + max(args.episodes, args.imitation_episodes)
    if args.seed < 0 or train_stop > VALIDATION_START:
        parser.error("Training seeds must lie in [0, 100000)")
    if VALIDATION_START + args.validation_cities > EVALUATION_START:
        parser.error("Validation seeds must lie in [100000, 200000)")

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    started = time.perf_counter()
    policy = Policy()
    sampler = _Sampler(args.seed, args.jobs, args.trucks, args.curriculum)
    validation = [
        generate_city(seed, jobs=args.jobs, trucks=args.trucks)
        for seed in range(VALIDATION_START, VALIDATION_START + args.validation_cities)
    ]
    pre_imitation_cost = _validation_cost(policy, validation)

    imitation_updates = 0
    imitation_loss = None
    if args.imitation_episodes > 0:
        imitation_scenarios = [sampler.scenario(args.seed + i) for i in range(args.imitation_episodes)]
        imitation_loss, imitation_updates = _imitate(
            policy, imitation_scenarios, args.imitation_epochs, args.imitation_learning_rate)

    initial_cost = best_cost = _validation_cost(policy, validation)
    best_weights = deepcopy(policy.state_dict())
    best_episode = 0
    validation_history = [{"episode": 0, "cost": initial_cost}]

    optimizer = torch.optim.Adam(policy.parameters(), lr=args.learning_rate)
    total_updates = max(1, math.ceil(args.episodes / args.batch_size))
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=total_updates, eta_min=args.learning_rate * 0.1)
    updates = 0
    sampled_cost_total = greedy_cost_total = 0.0
    batch = []  # (log_probs, entropies, sampled suffix costs, greedy suffix costs)

    def flush_batch(episode):
        nonlocal updates
        if not batch:
            return
        advantages = []
        for _, _, suffix, greedy_suffix in batch:
            for t, cost_to_go in enumerate(suffix):
                baseline = greedy_suffix[t] if t < len(greedy_suffix) else (
                    greedy_suffix[-1] if greedy_suffix else cost_to_go)
                advantages.append(cost_to_go - baseline)
        adv = torch.tensor(advantages, dtype=torch.float32)
        adv = ((adv - adv.mean()) / (adv.std() + 1e-8)).clamp(-5.0, 5.0)
        progress = (episode - 1) / max(1, args.episodes - 1)
        entropy_coef = args.entropy * (1.0 - progress)
        policy_terms, entropy_terms, cursor = [], [], 0
        for log_probs, entropies, suffix, _ in batch:
            for t in range(len(suffix)):
                policy_terms.append(adv[cursor] * log_probs[t])
                entropy_terms.append(entropies[t])
                cursor += 1
        loss = torch.stack(policy_terms).mean() - entropy_coef * torch.stack(entropy_terms).mean()
        optimizer.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(policy.parameters(), max_norm=1.0, error_if_nonfinite=True)
        optimizer.step()
        scheduler.step()
        updates += 1
        batch.clear()

    for episode in range(1, args.episodes + 1):
        scenario = sampler.scenario(args.seed + episode - 1)
        greedy_cost, greedy_events = _greedy_rollout(policy, scenario)
        greedy_suffix = _suffix_costs(greedy_events)
        sampled_cost, log_probs, entropies, suffix = _sample_rollout(policy, scenario)
        sampled_cost_total += sampled_cost
        greedy_cost_total += greedy_cost
        if log_probs:
            batch.append((log_probs, entropies, suffix, greedy_suffix))
        if episode % args.batch_size == 0 or episode == args.episodes:
            flush_batch(episode)
        if episode % args.validation_every == 0 or episode == args.episodes:
            cost = _validation_cost(policy, validation)
            validation_history.append({"episode": episode, "cost": cost})
            if cost < best_cost:
                best_cost = cost
                best_episode = episode
                best_weights = deepcopy(policy.state_dict())

    policy.load_state_dict(best_weights)
    policy.eval()
    metadata = {
        "algorithm": "behavior cloning (nearest expert) + REINFORCE return-to-go",
        "baseline": "current-policy greedy rollout suffix cost at the same decision index",
        "advantage_scaling": "per-step (sampled suffix cost - greedy suffix cost), batch-normalized, clamped to [-5, 5]",
        "entropy_coef": "linear decay from --entropy to 0 over RL episodes",
        "seed_range_convention": "half-open [start, stop)",
        "train_seed_range": {"start": args.seed, "stop": train_stop},
        "validation_seed_range": {
            "start": VALIDATION_START,
            "stop": VALIDATION_START + args.validation_cities,
        },
        "seed": args.seed,
        "episodes": args.episodes,
        "jobs": args.jobs,
        "trucks": args.trucks,
        "curriculum": bool(args.curriculum),
        "batch_size": args.batch_size,
        "learning_rate": args.learning_rate,
        "entropy": args.entropy,
        "imitation": {
            "expert": "nearest (released jobs only)",
            "episodes": args.imitation_episodes,
            "epochs": args.imitation_epochs,
            "learning_rate": args.imitation_learning_rate,
            "optimizer_updates": imitation_updates,
            "final_loss": imitation_loss,
            "pre_imitation_validation_cost": pre_imitation_cost,
        },
        "feature_dim": FEATURE_DIM,
        "cpu_threads": 1,
        "optimizer_updates": updates,
        "validation_every": args.validation_every,
        "selection": "lowest greedy validation cost; post-imitation weights included; earlier ties win",
        "selected_episode": best_episode,
        "initial_validation_cost": initial_cost,
        "best_validation_cost": best_cost,
        "validation_history": validation_history,
        "mean_sampled_training_cost": sampled_cost_total / args.episodes,
        "mean_greedy_training_cost": greedy_cost_total / args.episodes,
        "training_seconds": time.perf_counter() - started,
    }
    policy.save(args.output, metadata)
    print(json.dumps({"checkpoint": args.output, **metadata}, allow_nan=False))


if __name__ == "__main__":
    main()
