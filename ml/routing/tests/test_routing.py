"""Consumer-visible routing invariants, independent of the web application."""
import copy

import numpy as np
import pytest

from backend.app import config, routing
from ml.routing.simulator import City, generate_city


def scenario(jobs, trucks=1):
    return {"depot": {"lat": 34.0, "lon": -6.8}, "trucks": trucks, "jobs": jobs}


def job(identifier, *, release=0.0, load=100, lat=34.02):
    return {"id": identifier, "lat": lat, "lon": -6.8, "release": release, "load": load, "score": 80}


def finish(city, choose):
    rewards = 0
    for _ in range(4 * len(city.jobs) + 4):
        if city.done:
            break
        rewards += city.step(choose(city))
    assert city.done, "Policy failed to finish a feasible scenario"
    assert rewards == pytest.approx(-city.cost)
    assert sorted(visit["id"] for visit in city.visits) == sorted(item["id"] for item in city.jobs)
    assert all(visit["load"] <= config.TRUCK_CAPACITY_KG for visit in city.visits)
    assert all(visit["arrival"] >= visit["release"] for visit in city.visits)
    assert all(truck["load"] == 0 for truck in city.trucks)
    return city


def test_arrival_during_travel_does_not_retarget_committed_truck():
    city = City(scenario([job(0), job(1, release=0.01)]))
    assert city.actions == [0]
    city.step(0)
    ready = city.trucks[0]["ready"]
    assert city.now == pytest.approx(ready)
    assert city.now > 0.01
    assert city.actions == [1, -1]
    assert city.trace[0]["action"] == 0
    assert city.trace[0]["depart"] == 0
    city.step(1)
    assert city.done and city.visits[1]["arrival"] >= ready


def test_idle_truck_can_respond_while_another_travels():
    city = City(scenario([job(0), job(1, release=0.01)], trucks=2))
    city.step(0)
    assert city.now == pytest.approx(0.01)
    assert city.active == 1 and city.trucks[0]["ready"] > city.now
    city.step(1)
    assert {visit["truck"] for visit in city.visits} == {0, 1}
    assert city.trace[1]["depart"] == pytest.approx(0.01)


def test_unreleased_reports_do_not_change_policy_observations():
    a = scenario([job(0), job(1, release=0.1)])
    b = copy.deepcopy(a)
    b["jobs"][1].update(lat=35.0, score=1, load=500, release=2.0)
    first, second = City(a), City(b)
    assert first.actions == second.actions == [0]
    np.testing.assert_array_equal(first.features(), second.features())
    assert first.pending == second.pending


def test_invalid_action_does_not_mutate_state_and_full_truck_unloads():
    city = City(scenario([job(0, load=600), job(1, load=600)]))
    with pytest.raises(ValueError):
        city.step(99)
    assert city.metrics()["served"] == 0 and city.cost == 0
    reward = city.step(0)
    assert city.actions == [-1]
    before = copy.deepcopy(city.metrics())
    with pytest.raises(ValueError):
        city.step(1)
    assert city.metrics() == before
    reward += city.step(-1)
    assert city.trucks[0]["load"] == 0 and city.actions == [1]
    reward += city.step(1)
    assert city.done and reward == pytest.approx(-city.cost)
    assert [visit["load"] for visit in city.visits] == [600, 600]


def test_terminal_return_and_waiting_match_backend_for_one_job():
    item = job(0)
    city = City(scenario([item]))
    city.step(0)
    expected = routing.simulate(city.depot, [item])
    distance = routing.km(city.depot, item)
    assert city.cost == pytest.approx(expected["cost"])
    assert city.km == pytest.approx(2 * distance)
    assert city.now == pytest.approx(2 * distance / config.TRUCK_SPEED_KMH + config.STOP_MINUTES / 60)
    assert city.trucks[0]["lat"] == city.depot["lat"]


def test_waiting_starts_at_release_and_no_jobs_finish_without_travel():
    city = City(scenario([job(0, release=3.0)]))
    assert city.now == 3
    city.step(0)
    expected = 80 * routing.km(city.depot, job(0)) / config.TRUCK_SPEED_KMH
    assert city.risk_hours == pytest.approx(expected)
    empty = City(scenario([], trucks=2))
    assert empty.done and empty.cost == 0 and empty.actions == []


@pytest.mark.parametrize("change", [
    {"load": 601}, {"load": 0}, {"score": float("nan")}, {"release": -1},
    {"lat": 100}, {"id": -1},
])
def test_impossible_jobs_are_rejected(change):
    item = job(0)
    item.update(change)
    with pytest.raises(ValueError):
        City(scenario([item]))


def test_duplicate_ids_and_invalid_fleet_rejected():
    with pytest.raises(ValueError):
        City(scenario([job(0), job(0)]))
    with pytest.raises(ValueError):
        City(scenario([job(0)], trucks=0))
    with pytest.raises(ValueError):
        generate_city(0, jobs=0)


@pytest.mark.parametrize("name", ["nearest", "planner", "ortools"])
def test_baselines_finish_dynamic_cities_without_capacity_violations(name):
    from ml.routing import baselines

    choose = getattr(baselines, name)
    for seed in (200001, 200002):
        original = generate_city(seed, jobs=5, trucks=2)
        saved = copy.deepcopy(original)
        finish(City(original), choose)
        assert original == saved


def test_policy_scores_variable_actions_and_roundtrips_checkpoint(tmp_path):
    import torch
    from ml.routing.policy import Policy, load_policy

    torch.set_num_threads(1)
    torch.manual_seed(7)
    model = Policy()
    city = City(generate_city(200003, jobs=6))
    logits = model(torch.as_tensor(city.features()))
    assert logits.shape == (len(city.actions),) and torch.isfinite(logits).all()
    logits.log_softmax(0)[0].backward()
    assert any(parameter.grad is not None and torch.count_nonzero(parameter.grad) for parameter in model.parameters())
    path = tmp_path / "policy.pt"
    model.save(path, {"test": True})
    loaded = load_policy(path)
    assert loaded.choose(city) == model.choose(city)
    finish(city, loaded.choose)
