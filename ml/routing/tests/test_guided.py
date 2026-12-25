import random

import numpy as np

from ml.routing.baselines import planner
from ml.routing.evaluate import _run
from ml.routing.guided import GuidedPolicy, clone, finish, load, options
from ml.routing.simulator import City, generate_city


def test_untrained_policy_drives_like_the_planner_except_early_unloading():
    policy = GuidedPolicy()
    for seed in range(10):
        city = City(generate_city(seed, jobs=12, trucks=2))
        while not city.done:
            choice = policy.choose(city)
            assert choice in (planner(city), -1)
            city.step(choice)


def test_trying_an_option_does_not_change_the_city():
    city = City(generate_city(3, jobs=12, trucks=2))
    before = (city.cost, city.now, [dict(t) for t in city.trucks], set(city._reserved), len(city.visits), len(city.trace))
    trial = clone(city)
    trial.step(trial.actions[0])
    finish(trial)
    assert before == (city.cost, city.now, city.trucks, city._reserved, len(city.visits), len(city.trace))


def test_policy_cannot_see_future_reports():
    scenario = generate_city(5, jobs=16, trucks=2)
    changed = {**scenario, "jobs": [dict(j) for j in scenario["jobs"]]}
    for j in changed["jobs"]:
        if j["release"] > 0:
            j.update(score=100 - j["score"], load=77, lat=j["lat"] + 0.01)
    a, b = options(City(scenario)), options(City(changed))
    assert a[0] == b[0]
    assert np.array_equal(a[1], b[1]) and np.array_equal(a[2], b[2])


def test_any_network_output_gives_a_valid_day(tmp_path):
    import torch
    policy = GuidedPolicy()
    torch.nn.init.normal_(policy.head[-1].weight, std=5)
    policy.save(tmp_path / "p.pt", {})
    policy = load(tmp_path / "p.pt")
    for seed in range(8):
        _run(generate_city(seed, jobs=random.Random(seed).randint(1, 25), trucks=3), policy.choose)
