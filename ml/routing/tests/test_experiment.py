import pytest


def test_training_writes_reloadable_policy_and_held_out_metadata(tmp_path):
    from ml.routing.policy import load_policy
    from ml.routing.train import main

    checkpoint = tmp_path / "trained.pt"
    main(["--episodes", "2", "--jobs", "3", "--trucks", "1", "--batch-size", "2",
          "--validation-cities", "1", "--validation-every", "2", "--output", str(checkpoint)])
    policy = load_policy(checkpoint)
    assert policy.metadata["optimizer_updates"] == 1
    assert policy.metadata["train_seed_range"] == {"start": 0, "stop": 2}
    assert policy.metadata["validation_seed_range"]["start"] >= 100000
    assert policy.metadata["best_validation_cost"] <= policy.metadata["initial_validation_cost"]


def test_training_rejects_overlapping_seed_range(tmp_path):
    from ml.routing.train import main

    with pytest.raises(SystemExit) as error:
        main(["--episodes", "2", "--seed", "99999", "--output", str(tmp_path / "bad.pt")])
    assert error.value.code == 2
    assert not (tmp_path / "bad.pt").exists()


def test_evaluation_rejects_training_seeds(tmp_path):
    from ml.routing.evaluate import main
    from ml.routing.policy import Policy

    checkpoint = tmp_path / "policy.pt"
    Policy().save(checkpoint, {
        "train_seed_range": {"start": 0, "stop": 10},
        "validation_seed_range": {"start": 100000, "stop": 100002},
    })
    output = tmp_path / "bad.json"
    with pytest.raises(SystemExit) as error:
        main(["--checkpoint", str(checkpoint), "--cities", "1", "--seed", "0", "--output", str(output)])
    assert error.value.code == 2
    assert not output.exists()
