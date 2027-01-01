"""Food and body logs."""
from datetime import date, timedelta


def _write(conn, query: str, params: tuple):
    try:
        cur = conn.execute(query, params)
        row = cur.fetchone() if cur.description else None
        count = cur.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return row, count


def add_food(conn, user_id: int, day: date, item: str, calories: int) -> int:
    row, _ = _write(
        conn,
        "INSERT INTO food_logs (user_id, logged_on, item, calories) "
        "VALUES (%s, %s, %s, %s) RETURNING food_log_id",
        (user_id, day, item, calories),
    )
    return row[0]


def delete_food(conn, user_id: int, food_log_id: int) -> bool:
    _, count = _write(
        conn,
        "DELETE FROM food_logs WHERE food_log_id = %s AND user_id = %s",
        (food_log_id, user_id),
    )
    return count == 1


def food_day(conn, user_id: int, day: date) -> dict:
    """One day's entries, plus daily totals for the week ending on that day."""
    entries = conn.execute(
        "SELECT food_log_id, item, calories FROM food_logs "
        "WHERE user_id = %s AND logged_on = %s ORDER BY food_log_id",
        (user_id, day),
    ).fetchall()
    week = conn.execute(
        "SELECT logged_on, SUM(calories) FROM food_logs "
        "WHERE user_id = %s AND logged_on BETWEEN %s AND %s "
        "GROUP BY logged_on ORDER BY logged_on",
        (user_id, day - timedelta(days=6), day),
    ).fetchall()
    return {
        "day": day,
        "entries": [{"food_log_id": i, "item": name, "calories": kcal} for i, name, kcal in entries],
        "total": sum(row[2] for row in entries),
        "week": [{"day": d, "total": int(total)} for d, total in week],
    }


def save_body(conn, user_id: int, day: date, weight_kg: float, height_cm: int) -> None:
    _write(
        conn,
        "INSERT INTO body_logs (user_id, logged_on, weight_kg, height_cm) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT (user_id, logged_on) "
        "DO UPDATE SET weight_kg = EXCLUDED.weight_kg, height_cm = EXCLUDED.height_cm",
        (user_id, day, weight_kg, height_cm),
    )


def body_history(conn, user_id: int, limit: int = 10) -> list[dict]:
    rows = conn.execute(
        "SELECT logged_on, weight_kg, height_cm FROM body_logs "
        "WHERE user_id = %s ORDER BY logged_on DESC LIMIT %s",
        (user_id, limit),
    ).fetchall()
    return [{"day": d, "weight_kg": float(w), "height_cm": h} for d, w, h in rows]


def streak(conn, user_id: int, today: date) -> int:
    """Consecutive days with a completed session, ending today or yesterday."""
    rows = conn.execute(
        "SELECT DISTINCT completed_at FROM workout_sessions "
        "WHERE user_id = %s AND completed_at IS NOT NULL",
        (user_id,),
    ).fetchall()
    days = {row[0] for row in rows}
    day = today if today in days else today - timedelta(days=1)
    count = 0
    while day in days:
        count += 1
        day -= timedelta(days=1)
    return count
