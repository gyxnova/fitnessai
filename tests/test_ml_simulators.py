import json
from pathlib import Path

import pandas as pd
import pytest

from ml import simulate


def _make_candidates(request_count):
    rows = []
    available_minutes = (15, 30, 45)
    for request_id in range(request_count):
        for candidate_index in range(8):
            rows.append(
                {
                    "request_id": request_id,
                    "default_minutes": 5
                    + 5 * ((candidate_index + request_id) % 6),
                    "minutes_available": available_minutes[candidate_index // 4],
                    "user_level_rank": request_id % 3 + 1,
                    "exercise_level_rank": (candidate_index + request_id) % 3 + 1,
                    "goal_match": candidate_index % 2,
                    "needs_equipment": (candidate_index // 2) % 2,
                }
            )
    return pd.DataFrame(rows)


@pytest.fixture
def candidates():
    return _make_candidates(40)


def test_simulate_is_reproducible_for_a_seed_and_varies_between_seeds(candidates):
    first = simulate.simulate(candidates, seed=123)
    repeated = simulate.simulate(candidates, seed=123)
    different_seed = simulate.simulate(candidates, seed=456)

    pd.testing.assert_frame_equal(first, repeated)
    assert not first.equals(different_seed)


def test_simulate_shows_at_most_configured_candidates_per_request(candidates):
    outcomes = simulate.simulate(candidates)

    assert outcomes.groupby("request_id").size().le(
        simulate.PARAMS["shown_per_request"]
    ).all()


def test_simulate_completed_is_binary(candidates):
    outcomes = simulate.simulate(candidates)

    assert set(outcomes["completed"].unique()) <= {0, 1}


def test_model_feature_lists_exclude_simulation_outcomes():
    metadata_path = (
        Path(__file__).resolve().parents[1] / "ml" / "models" / "model_v2.json"
    )
    if not metadata_path.exists():
        pytest.skip(f"model metadata file is missing: {metadata_path}")

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    feature_lists = metadata["feature_lists"].values()
    model_features = {
        feature for feature_list in feature_lists for feature in feature_list
    }

    assert set(simulate.NOT_FEATURES).isdisjoint(model_features)


def test_equipment_completion_gap_grows_with_effect_scale():
    candidates = _make_candidates(1000)
    low_scale = simulate.simulate(candidates, seed=2026, scale=0.5)
    high_scale = simulate.simulate(candidates, seed=2026, scale=3.0)

    def equipment_completion_gap(outcomes):
        rates = outcomes.groupby("needs_equipment")["completed"].mean()
        return rates[0] - rates[1]

    assert equipment_completion_gap(high_scale) > equipment_completion_gap(low_scale)
