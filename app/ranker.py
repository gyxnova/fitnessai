import json
import logging
from pathlib import Path


MODEL_DIR = Path(__file__).resolve().parents[1] / "ml" / "models"
_UNLOADED = object()
_MODEL_CACHE = _UNLOADED
_HISTORY_PRIOR = 0.62

logger = logging.getLogger("fitnessai")


def compute_history(rows):
    hist_n = len(rows)
    completed = sum(row[0] for row in rows)
    equip_rows = [row for row in rows if row[1] == 1]
    long_rows = [row for row in rows if row[2] >= 15]
    hard_rows = [row for row in rows if row[3] >= 2]

    return {
        "hist_n": hist_n,
        "hist_rate": (completed + 5 * _HISTORY_PRIOR) / (hist_n + 5),
        "hist_n_equip": len(equip_rows),
        "hist_rate_equip": (
            sum(row[0] for row in equip_rows) + 3 * _HISTORY_PRIOR
        )
        / (len(equip_rows) + 3),
        "hist_n_long": len(long_rows),
        "hist_rate_long": (
            sum(row[0] for row in long_rows) + 5 * _HISTORY_PRIOR
        )
        / (len(long_rows) + 5),
        "hist_n_hard": len(hard_rows),
        "hist_rate_hard": (
            sum(row[0] for row in hard_rows) + 5 * _HISTORY_PRIOR
        )
        / (len(hard_rows) + 5),
    }


def fetch_history_rows(conn, user_id):
    query = """
        SELECT
            (ef.outcome = 'completed')::int,
            CASE WHEN EXISTS (
                SELECT 1
                FROM exercise_equipment ee
                WHERE ee.exercise_id = e.exercise_id
                  AND ee.equipment <> 'none'
            ) THEN 1 ELSE 0 END,
            e.default_minutes,
            CASE e.fitness_level
                WHEN 'beginner' THEN 1
                WHEN 'intermediate' THEN 2
                WHEN 'advanced' THEN 3
            END
        FROM exercise_feedback ef
        JOIN workout_sessions ws ON ws.session_id = ef.session_id
        JOIN exercises e ON e.exercise_id = ef.exercise_id
        WHERE ws.user_id = %s
    """
    with conn.cursor() as cur:
        cur.execute(query, (user_id,))
        return cur.fetchall()


def load_model():
    global _MODEL_CACHE
    if _MODEL_CACHE is not _UNLOADED:
        return _MODEL_CACHE

    model_path = MODEL_DIR / "model_v2.joblib"
    metadata_path = MODEL_DIR / "model_v2.json"
    if not model_path.is_file() or not metadata_path.is_file():
        logger.warning("ranker model files missing")
        _MODEL_CACHE = None
        return _MODEL_CACHE

    try:
        with metadata_path.open(encoding="utf-8") as file:
            meta = json.load(file)
    except Exception:
        logger.warning("ranker metadata unreadable")
        _MODEL_CACHE = None
        return _MODEL_CACHE

    try:
        import joblib
        import sklearn
    except Exception:
        logger.warning("ranker dependencies unavailable")
        _MODEL_CACHE = None
        return _MODEL_CACHE

    if (
        not isinstance(meta, dict)
        or meta.get("scikit_learn_version") != sklearn.__version__
    ):
        logger.warning("ranker scikit-learn version mismatch")
        _MODEL_CACHE = None
        return _MODEL_CACHE

    feature_list_names = {
        "hist_gradient_boosting_hist": "HIST",
        "hist_gradient_boosting_v1": "V1",
        "logistic_hist": "HIST",
        "logistic_hist_rel": "HIST_REL",
        "logistic_v1": "V1",
    }
    feature_list_name = feature_list_names.get(meta.get("chosen_scorer"))
    feature_lists = meta.get("feature_lists")
    if (
        feature_list_name is None
        or not isinstance(feature_lists, dict)
        or feature_list_name not in feature_lists
    ):
        logger.warning("ranker metadata unavailable")
        _MODEL_CACHE = None
        return _MODEL_CACHE
    meta["features"] = feature_lists[feature_list_name]

    try:
        model = joblib.load(model_path)
    except Exception:
        logger.warning("ranker model unavailable")
        _MODEL_CACHE = None
        return _MODEL_CACHE

    _MODEL_CACHE = (model, meta)
    return _MODEL_CACHE


def _fetch_user_facts(conn, user_id):
    query = """
        SELECT
            CASE u.fitness_level
                WHEN 'beginner' THEN 1
                WHEN 'intermediate' THEN 2
                WHEN 'advanced' THEN 3
            END,
            u.goal,
            COUNT(ue.equipment)::int,
            COALESCE(BOOL_OR(ue.equipment = 'dumbbells'), FALSE)::int,
            COALESCE(BOOL_OR(ue.equipment = 'mat'), FALSE)::int,
            COALESCE(BOOL_OR(ue.equipment = 'resistance band'), FALSE)::int,
            COALESCE(BOOL_OR(ue.equipment = 'barbell'), FALSE)::int
        FROM users u
        LEFT JOIN user_equipments ue ON ue.user_id = u.user_id
        WHERE u.user_id = %s
        GROUP BY u.fitness_level, u.goal
    """
    with conn.cursor() as cur:
        cur.execute(query, (user_id,))
        return cur.fetchone()


def _fetch_exercise_facts(conn, exercise_ids, user_goal):
    query = """
        SELECT
            e.exercise_id,
            CASE e.fitness_level
                WHEN 'beginner' THEN 1
                WHEN 'intermediate' THEN 2
                WHEN 'advanced' THEN 3
            END,
            COALESCE(BOOL_OR(ee.equipment <> 'none'), FALSE)::int,
            COALESCE(BOOL_OR(eg.goal = %s), FALSE)::int
        FROM exercises e
        LEFT JOIN exercise_equipment ee ON ee.exercise_id = e.exercise_id
        LEFT JOIN exercise_goals eg ON eg.exercise_id = e.exercise_id
        WHERE e.exercise_id = ANY(%s::int[])
        GROUP BY e.exercise_id, e.fitness_level
    """
    with conn.cursor() as cur:
        cur.execute(query, (user_goal, exercise_ids))
        return {
            exercise_id: {
                "exercise_level_rank": exercise_level_rank,
                "needs_equipment": needs_equipment,
                "goal_match": goal_match,
            }
            for exercise_id, exercise_level_rank, needs_equipment, goal_match
            in cur.fetchall()
        }


def _log_exception(exc):
    logger.warning("ranker failed: %s", type(exc).__name__)


def make_ranker(conn, user_id, minutes_available):
    try:
        from app import config

        if not config.RANKER_ENABLED:
            return None

        loaded = load_model()
        if loaded is None:
            return None
        model, meta = loaded

        with conn.transaction():
            history = compute_history(fetch_history_rows(conn, user_id))
            if history["hist_n"] < config.RANKER_MIN_HISTORY:
                return None

            user_facts = _fetch_user_facts(conn, user_id)
        (
            user_level_rank,
            user_goal,
            n_equipment,
            owns_dumbbells,
            owns_mat,
            owns_band,
            owns_barbell,
        ) = user_facts
        feature_names = meta["features"]

        def rank(candidates, area):
            try:
                if not candidates:
                    return candidates

                exercise_ids = [candidate[0] for candidate in candidates]
                with conn.transaction():
                    exercise_facts = _fetch_exercise_facts(
                        conn, exercise_ids, user_goal
                    )
                rows = []
                for exercise_id, _, default_minutes, _ in candidates:
                    facts = exercise_facts[exercise_id]
                    exercise_level_rank = facts["exercise_level_rank"]
                    row = {
                        "user_level_rank": user_level_rank,
                        "n_equipment": n_equipment,
                        "owns_dumbbells": owns_dumbbells,
                        "owns_mat": owns_mat,
                        "owns_band": owns_band,
                        "owns_barbell": owns_barbell,
                        "exercise_level_rank": exercise_level_rank,
                        "default_minutes": default_minutes,
                        "minutes_available": minutes_available,
                        "goal_match": facts["goal_match"],
                        "needs_equipment": facts["needs_equipment"],
                        "time_share": default_minutes / minutes_available,
                        "gap": user_level_rank - exercise_level_rank,
                        "difficulty": exercise_level_rank - 1,
                        "area": area,
                        "user_goal": user_goal,
                        **history,
                    }
                    rows.append(row)

                import pandas as pd

                features = pd.DataFrame(rows, columns=feature_names)
                scores = model.predict_proba(features)[:, 1]
                return [
                    candidate
                    for _, candidate in sorted(
                        zip(scores, candidates),
                        key=lambda scored: (
                            -float(scored[0]),
                            int(scored[1][0]),
                        ),
                    )
                ]
            except Exception as exc:
                _log_exception(exc)
                return candidates

        return rank
    except Exception as exc:
        _log_exception(exc)
        return None
