import json
from collections import Counter
from datetime import date

import numpy as np
import pytest

from app import config, plan_generator, ranker
from app.exercises import safe_exercises
from app.sessions import record_feedback, save_session
from ml.simulate_v2 import compute_history_features
from test_safety_profiles import _run_safety_profiles


AREAS = ("legs", "chest", "back", "shoulders", "arms", "core")


def _model_features():
    metadata_path = ranker.MODEL_DIR / "model_v2.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    return metadata["feature_lists"]["HIST"]


class _ScoringModel:
    def __init__(self, fail=False):
        self.fail = fail

    def predict_proba(self, features):
        if self.fail:
            raise RuntimeError("predict failed")
        scores = features["exercise_level_rank"].to_numpy() / 4
        return np.column_stack((1 - scores, scores))


def _use_fake_model(monkeypatch, fail=False):
    features = _model_features()
    model = _ScoringModel(fail=fail)
    monkeypatch.setattr(
        ranker,
        "load_model",
        lambda: (model, {"features": features}),
    )
    return model


def _area_candidate_list(conn, user_id, area, target_count=100):
    matched = safe_exercises(conn, user_id)
    general = safe_exercises(conn, user_id, goal="general_exercise")
    return plan_generator._area_candidates(
        conn,
        [exercise_id for exercise_id, _ in matched],
        [exercise_id for exercise_id, _ in general],
        area,
        target_count,
    )


@pytest.mark.parametrize("area", ("legs", "arms", "core"))
def test_disabled_ranker_preserves_default_plans(conn, monkeypatch, area):
    # Disabled ranking must match the existing planner path.
    monkeypatch.setattr(config, "RANKER_ENABLED", False)
    monkeypatch.setattr(config, "RANKER_MIN_HISTORY", 30)
    actual = plan_generator.build_session(conn, 4, area, 30)
    monkeypatch.setattr(plan_generator, "make_ranker", lambda *_: None)
    expected = plan_generator.build_session(conn, 4, area, 30)
    assert actual == expected


def test_failed_ranker_query_does_not_poison_the_connection(conn, monkeypatch):
    monkeypatch.setattr(config, "RANKER_ENABLED", False)
    expected = plan_generator.build_session(conn, 4, "arms", 30)

    monkeypatch.setattr(config, "RANKER_ENABLED", True)
    monkeypatch.setattr(config, "RANKER_MIN_HISTORY", 0)
    _use_fake_model(monkeypatch)

    def fail_fetch_history_rows(conn, user_id):
        conn.execute("SELECT 1 FROM table_that_does_not_exist")

    monkeypatch.setattr(ranker, "fetch_history_rows", fail_fetch_history_rows)
    actual = plan_generator.build_session(conn, 4, "arms", 30)

    assert actual == expected
    assert conn.execute("SELECT 1").fetchone() == (1,)


@pytest.mark.parametrize(
    "case",
    ("missing_model", "short_history", "predict_error", "empty", "singleton"),
)
def test_ranker_fallbacks_preserve_candidate_order(conn, monkeypatch, case):
    # Ranker fallbacks must never raise or alter candidate ordering.
    monkeypatch.setattr(config, "RANKER_ENABLED", True)
    monkeypatch.setattr(config, "RANKER_MIN_HISTORY", 1 if case == "short_history" else 0)
    candidates = list(reversed(_area_candidate_list(conn, 4, "arms")))
    assert len(candidates) >= 2
    if case == "missing_model":
        monkeypatch.setattr(ranker, "load_model", lambda: None)
    else:
        _use_fake_model(monkeypatch, fail=case == "predict_error")
    if case == "empty":
        candidates = []
    elif case == "singleton":
        candidates = candidates[:1]
    rank = ranker.make_ranker(conn, 4, 30)
    result = rank(candidates, "arms") if rank is not None else candidates
    assert result == candidates


def test_ranked_candidates_remain_permutations_and_plans_stay_safe(
    conn, monkeypatch
):
    # Ranking must preserve candidate membership and safety for seeded users.
    monkeypatch.setattr(config, "RANKER_ENABLED", True)
    monkeypatch.setattr(config, "RANKER_MIN_HISTORY", 0)
    _use_fake_model(monkeypatch)
    for user_id in range(1, 5):
        rank = ranker.make_ranker(conn, user_id, 30)
        assert rank is not None
        safe_ids = {
            exercise_id for exercise_id, _ in safe_exercises(conn, user_id)
        }
        safe_ids.update(
            exercise_id
            for exercise_id, _ in safe_exercises(
                conn, user_id, goal="general_exercise"
            )
        )
        for area in AREAS:
            candidates = _area_candidate_list(conn, user_id, area)
            ranked = rank(candidates, area)
            assert len(ranked) == len(candidates)
            assert Counter(ranked) == Counter(candidates)
            plan = plan_generator.build_session(conn, user_id, area, 30)
            assert {
                item["exercise_id"] for item in plan["exercises"]
            } <= safe_ids


def test_goal_matched_items_stay_before_fallback_items(conn, monkeypatch):
    # Each candidate group is ranked independently to retain goal precedence.
    monkeypatch.setattr(config, "RANKER_ENABLED", True)
    monkeypatch.setattr(config, "RANKER_MIN_HISTORY", 0)
    _use_fake_model(monkeypatch)
    candidates = _area_candidate_list(conn, 4, "arms", target_count=100)
    assert any(not item[3] for item in candidates)
    assert any(item[3] for item in candidates)
    plan = plan_generator.build_session(
        conn, 4, "arms", 1000, target_count=100
    )
    fallback_positions = [
        index
        for index, item in enumerate(plan["exercises"])
        if item["from_fallback"]
    ]
    matched_positions = [
        index
        for index, item in enumerate(plan["exercises"])
        if not item["from_fallback"]
    ]
    assert matched_positions
    assert fallback_positions
    assert max(matched_positions) < min(fallback_positions)


def test_history_features_match_simulator_for_random_rows():
    # The ranker history calculation must match simulation v2 exactly.
    rng = np.random.default_rng(2026)
    for _ in range(200):
        rows = [
            (
                int(rng.integers(0, 2)),
                int(rng.integers(0, 2)),
                int(rng.choice((5, 10, 15, 20))),
                int(rng.integers(1, 4)),
            )
            for _ in range(int(rng.integers(0, 61)))
        ]
        actual = ranker.compute_history(rows)
        expected = compute_history_features(rows)
        for feature, expected_value in expected.items():
            if feature.startswith("hist_rate"):
                assert actual[feature] == pytest.approx(
                    expected_value, rel=1e-9
                )
            else:
                assert actual[feature] == expected_value


def _save_feedback(conn, user_id, outcomes):
    candidates = safe_exercises(conn, user_id)
    candidate_ids = {exercise_id for exercise_id, _ in candidates}
    candidates.extend(
        candidate
        for candidate in safe_exercises(
            conn, user_id, goal="general_exercise"
        )
        if candidate[0] not in candidate_ids
    )
    chosen = candidates[:len(outcomes)]
    assert len(chosen) == len(outcomes)
    exercise_ids = [exercise_id for exercise_id, _ in chosen]
    facts = conn.execute(
        """
        SELECT e.exercise_id, e.default_minutes, e.fitness_level,
            CASE WHEN EXISTS (
                SELECT 1
                FROM exercise_equipment ee
                WHERE ee.exercise_id = e.exercise_id
                  AND ee.equipment <> 'none'
            ) THEN 1 ELSE 0 END
        FROM exercises e
        WHERE e.exercise_id = ANY(%s::int[])
        """,
        (exercise_ids,),
    ).fetchall()
    by_id = {row[0]: row for row in facts}
    session_id = save_session(
        conn,
        user_id,
        date(2026, 11, 21),
        {
            "exercises": [
                {"exercise_id": exercise_id, "planned_minutes": 2}
                for exercise_id in exercise_ids
            ]
        },
    )
    for (exercise_id, _), outcome in zip(chosen, outcomes):
        record_feedback(conn, session_id, user_id, exercise_id, outcome)
    expected = []
    level_rank = {"beginner": 1, "intermediate": 2, "advanced": 3}
    for (exercise_id, _), outcome in zip(chosen, outcomes):
        _, default_minutes, fitness_level, needs_equipment = by_id[exercise_id]
        expected.append(
            (
                int(outcome == "completed"),
                needs_equipment,
                default_minutes,
                level_rank[fitness_level],
            )
        )
    return Counter(expected)


def test_fetch_history_rows_returns_only_the_users_feedback(conn):
    # Feedback rows must be owned by the session's user.
    expected_user_one = _save_feedback(
        conn, 1, ("completed", "completed", "skipped")
    )
    expected_user_two = _save_feedback(conn, 2, ("completed",))
    actual_user_one = Counter(ranker.fetch_history_rows(conn, 1))
    actual_user_two = Counter(ranker.fetch_history_rows(conn, 2))
    assert actual_user_one == expected_user_one
    assert actual_user_two == expected_user_two


def _create_ranker_user(conn):
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (date_of_birth, fitness_level, goal, diet_type)
            VALUES (%s, %s, %s, %s)
            RETURNING user_id
            """,
            (date(1990, 1, 1), "advanced", "gain_weight", "veg"),
        )
        user_id = cur.fetchone()[0]
        cur.executemany(
            """
            INSERT INTO user_equipments (user_id, equipment)
            VALUES (%s, %s)
            """,
            [
                (user_id, "dumbbells"),
                (user_id, "mat"),
                (user_id, "resistance band"),
                (user_id, "barbell"),
            ],
        )
    conn.commit()
    return user_id


def _save_history_pattern(conn, user_id, exercises, equipment_skipped):
    duration = sum(default_minutes for _, default_minutes, _ in exercises)
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO workout_sessions (user_id, planned_date, status, duration)
            VALUES (%s, %s, %s, %s)
            RETURNING session_id
            """,
            (user_id, date(2026, 11, 21), "completed", duration),
        )
        session_id = cur.fetchone()[0]
        outcomes = [
            "skipped" if bool(needs_equipment) == equipment_skipped else "completed"
            for _, _, needs_equipment in exercises
        ]
        cur.executemany(
            """
            INSERT INTO session_exercises
                (session_id, exercise_id, position, planned_minutes, completed)
            VALUES (%s, %s, %s, %s, %s)
            """,
            [
                (
                    session_id,
                    exercise_id,
                    position,
                    default_minutes,
                    outcome == "completed",
                )
                for position, (
                    (exercise_id, default_minutes, _),
                    outcome,
                ) in enumerate(zip(exercises, outcomes), start=1)
            ],
        )
        cur.executemany(
            """
            INSERT INTO exercise_feedback (session_id, exercise_id, outcome)
            VALUES (%s, %s, %s)
            """,
            [
                (session_id, exercise_id, outcome)
                for (exercise_id, _, _), outcome in zip(exercises, outcomes)
            ],
        )
    conn.commit()


def _arm_candidates(conn, user_id):
    return _area_candidate_list(conn, user_id, "arms", target_count=1000)


def _first_equipment_positions(conn, candidates, ranked):
    exercise_ids = [candidate[0] for candidate in candidates]
    facts = conn.execute(
        """
        SELECT e.exercise_id,
            CASE WHEN EXISTS (
                SELECT 1
                FROM exercise_equipment ee
                WHERE ee.exercise_id = e.exercise_id
                  AND ee.equipment <> 'none'
            ) THEN 1 ELSE 0 END
        FROM exercises e
        WHERE e.exercise_id = ANY(%s::int[])
        """,
        (exercise_ids,),
    ).fetchall()
    needs_equipment = dict(facts)
    non_equipment = [
        index
        for index, candidate in enumerate(ranked)
        if not needs_equipment[candidate[0]]
    ]
    equipment = [
        index
        for index, candidate in enumerate(ranked)
        if needs_equipment[candidate[0]]
    ]
    assert non_equipment
    assert equipment
    return min(non_equipment), min(equipment)


def test_real_model_uses_user_equipment_history(conn, monkeypatch):
    # Equipment history should reverse relative preference in the real model.
    monkeypatch.setattr(config, "RANKER_ENABLED", True)
    monkeypatch.setattr(config, "RANKER_MIN_HISTORY", 10)
    metadata = json.loads(
        (ranker.MODEL_DIR / "model_v2.json").read_text(encoding="utf-8")
    )
    import sklearn

    if metadata["scikit_learn_version"] != sklearn.__version__:
        pytest.skip("model and installed scikit-learn versions differ")
    loaded = ranker.load_model()
    assert loaded is not None
    exercise_facts = conn.execute(
        """
        SELECT e.exercise_id, e.default_minutes,
            CASE WHEN EXISTS (
                SELECT 1
                FROM exercise_equipment ee
                WHERE ee.exercise_id = e.exercise_id
                  AND ee.equipment <> 'none'
            ) THEN 1 ELSE 0 END
        FROM exercises e
        ORDER BY e.exercise_id
        """
    ).fetchall()
    equipment = [row for row in exercise_facts if row[2]][:20]
    no_equipment = [row for row in exercise_facts if not row[2]][:20]
    assert len(equipment) == 20
    assert len(no_equipment) == 20
    history_exercises = equipment + no_equipment

    user_a = _create_ranker_user(conn)
    user_b = _create_ranker_user(conn)
    _save_history_pattern(conn, user_a, history_exercises, equipment_skipped=True)
    _save_history_pattern(conn, user_b, history_exercises, equipment_skipped=False)

    candidates_a = _arm_candidates(conn, user_a)
    candidates_b = _arm_candidates(conn, user_b)
    assert any(not item[3] for item in candidates_a)
    assert any(item[3] for item in candidates_a)
    rank_a = ranker.make_ranker(conn, user_a, 30)
    rank_b = ranker.make_ranker(conn, user_b, 30)
    assert rank_a is not None
    assert rank_b is not None
    first_none_a, first_equipment_a = _first_equipment_positions(
        conn, candidates_a, rank_a(candidates_a, "arms")
    )
    first_none_b, first_equipment_b = _first_equipment_positions(
        conn, candidates_b, rank_b(candidates_b, "arms")
    )
    assert first_none_a < first_equipment_a
    assert first_equipment_b < first_none_b


def test_ranked_safety_profiles_have_no_violations(conn, monkeypatch):
    # The full randomized safety suite must remain valid with ranking enabled.
    monkeypatch.setattr(config, "RANKER_ENABLED", True)
    monkeypatch.setattr(config, "RANKER_MIN_HISTORY", 0)
    if ranker.load_model() is None:
        _use_fake_model(monkeypatch)
    assert _run_safety_profiles(conn) == 0
