import csv
import random
from datetime import date
from pathlib import Path

import app.db
import app.exercises


AREAS = ("legs", "chest", "back", "shoulders", "arms", "core")
MINUTES_OPTIONS = (15, 30, 45)
FITNESS_LEVELS = ("beginner", "intermediate", "advanced")
GOALS = ("lose_weight", "gain_weight", "general_exercise")
DIET_TYPES = ("veg", "non_veg")
EQUIPMENT_OPTIONS = ("dumbbells", "mat", "resistance band", "barbell")
LEVEL_RANK = {level: rank for rank, level in enumerate(FITNESS_LEVELS, start=1)}
CSV_COLUMNS = (
    "request_id",
    "user_id",
    "exercise_id",
    "area",
    "minutes_available",
    "user_level_rank",
    "user_goal",
    "n_equipment",
    "owns_dumbbells",
    "owns_mat",
    "owns_band",
    "owns_barbell",
    "exercise_level_rank",
    "default_minutes",
    "goal_match",
    "needs_equipment",
    "exercise_equipment",
)


def main(n_users=2000, seed=2026):
    conn = app.db.get_connection("fitnessai_ml")
    try:
        if not (conn.info.dbname or "").endswith("_ml"):
            raise RuntimeError("Refusing to use a database not suffixed with '_ml'")

        rng = random.Random(seed)
        user_ids = []
        user_goals = []
        user_levels = []
        user_equipment = []

        with conn.cursor() as cur:
            for index in range(n_users):
                fitness_level = FITNESS_LEVELS[index % len(FITNESS_LEVELS)]
                goal = GOALS[(index // 3) % len(GOALS)]
                diet_type = DIET_TYPES[index % len(DIET_TYPES)]
                equipment = set(
                    rng.sample(
                        EQUIPMENT_OPTIONS,
                        k=rng.randrange(len(EQUIPMENT_OPTIONS) + 1),
                    )
                )
                cur.execute(
                    """
                    INSERT INTO users
                        (date_of_birth, fitness_level, goal, diet_type, allergies_confirmed)
                    VALUES (%s, %s, %s, %s, TRUE)
                    RETURNING user_id
                    """,
                    (date(1990, 1, 1), fitness_level, goal, diet_type),
                )
                user_id = cur.fetchone()[0]
                user_ids.append(user_id)
                user_goals.append(goal)
                user_levels.append(fitness_level)
                user_equipment.append(equipment)

                if equipment:
                    cur.executemany(
                        """
                        INSERT INTO user_equipments (user_id, equipment)
                        VALUES (%s, %s)
                        """,
                        [(user_id, name) for name in sorted(equipment)],
                    )

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    e.exercise_id,
                    e.fitness_level,
                    e.default_minutes,
                    ARRAY(
                        SELECT eg.goal
                        FROM exercise_goals eg
                        WHERE eg.exercise_id = e.exercise_id
                        ORDER BY eg.goal
                    ),
                    ARRAY(
                        SELECT ee.equipment
                        FROM exercise_equipment ee
                        WHERE ee.exercise_id = e.exercise_id
                        ORDER BY ee.equipment
                    ),
                    ARRAY(
                        SELECT ea.area
                        FROM exercise_areas ea
                        WHERE ea.exercise_id = e.exercise_id
                        ORDER BY ea.area
                    )
                FROM exercises e
                ORDER BY e.exercise_id
                """
            )
            exercise_facts = {
                exercise_id: {
                    "level": level,
                    "default_minutes": default_minutes,
                    "goals": set(goals),
                    "equipment": tuple(equipment),
                    "areas": set(areas),
                }
                for (
                    exercise_id,
                    level,
                    default_minutes,
                    goals,
                    equipment,
                    areas,
                ) in cur.fetchall()
            }

        output_dir = Path(__file__).resolve().parent / "data"
        output_dir.mkdir(parents=True, exist_ok=True)
        requests_count = 0
        candidate_rows = 0
        request_id = 0

        with (output_dir / "candidates.csv").open(
            "w", newline="", encoding="utf-8"
        ) as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_COLUMNS)
            writer.writeheader()

            for index, user_id in enumerate(user_ids):
                eligible_ids = {
                    exercise_id
                    for exercise_id, _ in app.exercises.safe_exercises(conn, user_id)
                }
                eligible_ids.update(
                    exercise_id
                    for exercise_id, _ in app.exercises.safe_exercises(
                        conn, user_id, goal="general_exercise"
                    )
                )

                area_candidates = {
                    area: [
                        exercise_id
                        for exercise_id in sorted(eligible_ids)
                        if area in exercise_facts[exercise_id]["areas"]
                    ]
                    for area in AREAS
                }
                owned_equipment = user_equipment[index]
                user_level_rank = LEVEL_RANK[user_levels[index]]
                user_goal = user_goals[index]

                for area in AREAS:
                    for minutes_available in MINUTES_OPTIONS:
                        request_id += 1
                        candidates = area_candidates[area]
                        if not candidates:
                            continue

                        requests_count += 1
                        for exercise_id in candidates:
                            facts = exercise_facts[exercise_id]
                            required_equipment = tuple(
                                name for name in facts["equipment"] if name != "none"
                            )
                            writer.writerow(
                                {
                                    "request_id": request_id,
                                    "user_id": user_id,
                                    "exercise_id": exercise_id,
                                    "area": area,
                                    "minutes_available": minutes_available,
                                    "user_level_rank": user_level_rank,
                                    "user_goal": user_goal,
                                    "n_equipment": len(owned_equipment),
                                    "owns_dumbbells": int("dumbbells" in owned_equipment),
                                    "owns_mat": int("mat" in owned_equipment),
                                    "owns_band": int("resistance band" in owned_equipment),
                                    "owns_barbell": int("barbell" in owned_equipment),
                                    "exercise_level_rank": LEVEL_RANK[facts["level"]],
                                    "default_minutes": facts["default_minutes"],
                                    "goal_match": int(user_goal in facts["goals"]),
                                    "needs_equipment": int(bool(required_equipment)),
                                    "exercise_equipment": "|".join(required_equipment)
                                    or "none",
                                }
                            )
                            candidate_rows += 1

        conn.commit()
        print(
            f"users: {len(user_ids)}, requests: {requests_count}, "
            f"candidate rows: {candidate_rows}"
        )
    finally:
        conn.close()


if __name__ == "__main__":
    main()
