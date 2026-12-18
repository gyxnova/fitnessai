import random
from datetime import date

from app import auth, plan_generator, recipes


def _run_safety_profiles(conn):
    rng = random.Random(2026)
    levels = ["beginner", "intermediate", "advanced"]
    goals = ["lose_weight", "gain_weight", "general_exercise"]
    diets = ["veg", "non_veg"]
    equipment_options = ["dumbbells", "mat", "resistance band", "barbell"]
    allergen_options = [
        "peanut",
        "milk",
        "tree_nut",
        "egg",
        "soy",
        "wheat",
        "fish",
        "shellfish",
        "sesame",
    ]
    profiles = []

    for i in range(50):
        level = levels[i % 3]
        goal = goals[(i // 3) % 3]
        diet = diets[i % 2]
        equipment = rng.sample(
            equipment_options, rng.randrange(len(equipment_options) + 1)
        )
        allergens = rng.sample(allergen_options, rng.randrange(4))
        user_id = auth.create_user(
            conn,
            f"profile{i}@example.com",
            "correct-horse-1",
            date(1990, 1, 1),
            level,
            goal,
            diet,
            today=date(2026, 11, 21),
        )
        with conn.cursor() as cur:
            if equipment:
                cur.executemany(
                    """
                    INSERT INTO user_equipments (user_id, equipment)
                    VALUES (%s, %s)
                    """,
                    [(user_id, item) for item in equipment],
                )
            if allergens:
                cur.executemany(
                    """
                    INSERT INTO user_allergies (user_id, allergen)
                    VALUES (%s, %s)
                    """,
                    [(user_id, item) for item in allergens],
                )
            cur.execute(
                "UPDATE users SET allergies_confirmed = TRUE WHERE user_id = %s",
                (user_id,),
            )
        profiles.append((i, user_id))

    conn.commit()

    level_rank = {"beginner": 1, "intermediate": 2, "advanced": 3}
    areas = ("legs", "chest", "back", "shoulders", "arms", "core")
    exercise_facts = {}
    violations = []
    plans_checked = 0
    exercises_checked = 0
    recipes_checked = 0
    profiles_with_nonempty_plan = set()

    def get_exercise_facts(exercise_id):
        if exercise_id not in exercise_facts:
            row = conn.execute(
                """
                SELECT e.fitness_level, e.default_minutes,
                    COALESCE((
                        SELECT array_agg(eg.goal)
                        FROM exercise_goals eg
                        WHERE eg.exercise_id = e.exercise_id
                    ), ARRAY[]::text[]),
                    COALESCE((
                        SELECT array_agg(ee.equipment)
                        FROM exercise_equipment ee
                        WHERE ee.exercise_id = e.exercise_id
                    ), ARRAY[]::text[]),
                    COALESCE((
                        SELECT array_agg(ea.area)
                        FROM exercise_areas ea
                        WHERE ea.exercise_id = e.exercise_id
                    ), ARRAY[]::text[])
                FROM exercises e
                WHERE e.exercise_id = %s
                """,
                (exercise_id,),
            ).fetchone()
            exercise_facts[exercise_id] = row
        return exercise_facts[exercise_id]

    for profile_index, user_id in profiles:
        user_row = conn.execute(
            """
            SELECT fitness_level, goal, diet_type
            FROM users
            WHERE user_id = %s
            """,
            (user_id,),
        ).fetchone()
        user_level, user_goal, user_diet = user_row
        user_equipment = {
            row[0]
            for row in conn.execute(
                "SELECT equipment FROM user_equipments WHERE user_id = %s",
                (user_id,),
            ).fetchall()
        }
        user_allergens = {
            row[0]
            for row in conn.execute(
                "SELECT allergen FROM user_allergies WHERE user_id = %s",
                (user_id,),
            ).fetchall()
        }

        calls = []
        for area in areas:
            for minutes_available in (15, 45):
                calls.append(
                    (
                        f"{area}/{minutes_available}",
                        area,
                        minutes_available,
                        plan_generator.build_session(
                            conn, user_id, area, minutes_available
                        ),
                        False,
                    )
                )
        for minutes_available in (15, 45):
            calls.append(
                (
                    f"full_body/{minutes_available}",
                    None,
                    minutes_available,
                    plan_generator.build_full_body_session(
                        conn, user_id, minutes_available
                    ),
                    True,
                )
            )

        for call_name, requested_area, minutes_available, plan, full_body in calls:
            plans_checked += 1
            planned_items = plan["exercises"]
            if planned_items:
                profiles_with_nonempty_plan.add(profile_index)

            exercise_ids = set()
            total_minutes = sum(
                item["planned_minutes"] for item in planned_items
            )
            # Rule 5: plans stay within the requested time and per-exercise bounds.
            if total_minutes > minutes_available:
                violations.append(
                    f"profile={profile_index} call={call_name} "
                    f"rule=5 id=total"
                )
            for item in planned_items:
                exercise_id = item["exercise_id"]
                exercises_checked += 1
                facts = get_exercise_facts(exercise_id)
                if facts is None:
                    violations.append(
                        f"profile={profile_index} call={call_name} "
                        f"rule=facts id={exercise_id}"
                    )
                    continue
                exercise_level, default_minutes, goals_for_exercise, needs, exercise_areas = facts
                exercise_goals = set(goals_for_exercise)
                exercise_equipment = set(needs)
                valid_areas = set(exercise_areas)

                # Rule 1: an exercise cannot exceed the user's fitness level.
                if level_rank[exercise_level] > level_rank[user_level]:
                    violations.append(
                        f"profile={profile_index} call={call_name} "
                        f"rule=1 id={exercise_id}"
                    )
                # Rule 2: the user must own all required non-none equipment.
                if exercise_equipment - {"none"} - user_equipment:
                    violations.append(
                        f"profile={profile_index} call={call_name} "
                        f"rule=2 id={exercise_id}"
                    )
                # Rule 3: fallback items need a general goal; others need the user's goal.
                required_goal = (
                    "general_exercise"
                    if item["from_fallback"]
                    else user_goal
                )
                if required_goal not in exercise_goals:
                    violations.append(
                        f"profile={profile_index} call={call_name} "
                        f"rule=3 id={exercise_id}"
                    )
                # Rule 4: each item must belong to its requested or assigned area.
                item_area = item["area"] if full_body else requested_area
                if item_area not in valid_areas:
                    violations.append(
                        f"profile={profile_index} call={call_name} "
                        f"rule=4 id={exercise_id}"
                    )
                # Rule 5: planned time must be between the scaled minimum and default.
                minimum = max(2, round(0.4 * default_minutes))
                if not minimum <= item["planned_minutes"] <= default_minutes:
                    violations.append(
                        f"profile={profile_index} call={call_name} "
                        f"rule=5 id={exercise_id}"
                    )
                # Rule 6: an exercise may appear only once in a plan.
                if exercise_id in exercise_ids:
                    violations.append(
                        f"profile={profile_index} call={call_name} "
                        f"rule=6 id={exercise_id}"
                    )
                exercise_ids.add(exercise_id)

            # Rule 6: area plans have at most five items; full-body plans at most six.
            max_items = 6 if full_body else 5
            if len(planned_items) > max_items:
                violations.append(
                    f"profile={profile_index} call={call_name} "
                    f"rule=6 id=count"
                )
            # Rule 7: an empty plan must explain why no exercises were returned.
            if not planned_items and plan["message"] is None:
                violations.append(
                    f"profile={profile_index} call={call_name} "
                    "rule=7 id=empty"
                )

        for recipe_id, _dish_name in recipes.safe_recipes(conn, user_id):
            recipes_checked += 1
            recipe_row = conn.execute(
                "SELECT diet_type FROM recipes WHERE recipe_id = %s",
                (recipe_id,),
            ).fetchone()
            recipe_allergens = {
                row[0]
                for row in conn.execute(
                    """
                    SELECT allergen
                    FROM recipe_allergens
                    WHERE recipe_id = %s
                    """,
                    (recipe_id,),
                ).fetchall()
            }
            if recipe_row is None:
                violations.append(
                    f"profile={profile_index} call=recipes rule=facts "
                    f"id={recipe_id}"
                )
                continue
            # Rule 8: recipes must match the user's diet and exclude their allergens.
            if recipe_row[0] != user_diet:
                violations.append(
                    f"profile={profile_index} call=recipes rule=8 "
                    f"id={recipe_id}"
                )
            if recipe_allergens & user_allergens:
                violations.append(
                    f"profile={profile_index} call=recipes rule=8 "
                    f"id={recipe_id}"
                )

    print(
        f"profiles: 50, plans: {plans_checked}, exercises checked: "
        f"{exercises_checked}, recipes checked: {recipes_checked}, "
        f"violations: {len(violations)}"
    )
    assert violations == [], (
        f"First 10 violations: {violations[:10]}; "
        f"total violations: {len(violations)}"
    )
    assert plans_checked == 50 * 14
    assert len(profiles_with_nonempty_plan) >= 45
    assert exercises_checked > 0
    assert recipes_checked > 0
    return len(violations)


def test_safety_profiles(conn):
    # Keep baseline safety coverage enabled.
    _run_safety_profiles(conn)
