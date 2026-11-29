def safe_recipes(conn, user_id):
    """Return recipe ID and name pairs safe for the user."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT recipes.recipe_id, recipes.dish_name
            FROM recipes, users
            WHERE users.user_id = %s AND users.diet_type = recipes.diet_type
            AND NOT EXISTS (
                SELECT 1
                FROM user_allergies ua
                WHERE ua.user_id = users.user_id AND ua.allergen IN (
                    SELECT ra.allergen
                    FROM recipe_allergens ra
                    WHERE ra.recipe_id = recipes.recipe_id
                )
            )
            """,
            (user_id,),
        )
        return cur.fetchall()


def allergies_confirmed(conn, user_id):
    """Return whether the user confirmed their allergies."""
    row = conn.execute(
        "SELECT allergies_confirmed FROM users WHERE user_id = %s",
        (user_id,),
    ).fetchone()
    return bool(row[0]) if row is not None else False

