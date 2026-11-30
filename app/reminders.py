from datetime import date, timedelta

from app.missed_workout import next_action


REMINDER_MESSAGES: dict[str, str] = {
    "gentle_remind": "Your workout is planned for today. Ready when you are.",
    "remind": "Missed yesterday? A short session today gets you back on track.",
    "shorter_session": "Short on time? We can shorten your session so it fits.",
    "adjust_plan": "Want to adjust your plan so it fits your week better?",
}


def generate_reminders(conn, today: date, max_days_late: int = 14) -> int:
    """Create any current-stage reminders that do not already exist."""
    inserted = 0
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT ws.session_id, ws.status, ws.completed_at,
                       ws.planned_date, u.missed_threshold_days
                FROM workout_sessions ws
                JOIN users u ON u.user_id = ws.user_id
                WHERE ws.completed_at IS NULL
                  AND ws.status IN (%s, %s)
                  AND ws.planned_date <= %s
                  AND ws.planned_date >= %s
                  AND u.reminders_enabled = TRUE
                """,
                (
                    "planned",
                    "missed",
                    today,
                    today - timedelta(days=max_days_late),
                ),
            )
            sessions = cur.fetchall()
            for session_id, status, completed_at, planned_date, threshold in sessions:
                action = next_action(
                    status, completed_at, planned_date, today, threshold
                )
                if action != "none":
                    cur.execute(
                        """
                        INSERT INTO reminders (session_id, action)
                        VALUES (%s, %s)
                        ON CONFLICT (session_id, action) DO NOTHING
                        """,
                        (session_id, action),
                    )
                    if cur.rowcount == 1:
                        inserted += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return inserted


def list_reminders(conn, user_id: int, unread_only: bool = False) -> list[dict]:
    """Return the user's reminders newest first."""
    settings = conn.execute(
        "SELECT reminders_enabled FROM users WHERE user_id = %s",
        (user_id,),
    ).fetchone()
    if settings is None or not settings[0]:
        return []

    rows = conn.execute(
        """
        SELECT r.reminder_id, r.session_id, r.action, r.created_at, r.read_at
        FROM reminders r
        JOIN workout_sessions ws ON ws.session_id = r.session_id
        WHERE ws.user_id = %s
          AND (%s = FALSE OR r.read_at IS NULL)
        ORDER BY r.created_at DESC, r.reminder_id DESC
        """,
        (user_id, unread_only),
    ).fetchall()
    return [
        {
            "reminder_id": row[0],
            "session_id": row[1],
            "action": row[2],
            "message": REMINDER_MESSAGES[row[2]],
            "created_at": row[3],
            "read_at": row[4],
        }
        for row in rows
    ]


def mark_read(conn, user_id: int, reminder_id: int) -> bool:
    """Mark one unread reminder owned by the user as read."""
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE reminders
                SET read_at = now()
                WHERE reminder_id = %s
                  AND read_at IS NULL
                  AND session_id IN (
                      SELECT session_id
                      FROM workout_sessions
                      WHERE user_id = %s
                  )
                """,
                (reminder_id, user_id),
            )
            updated = cur.rowcount == 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return updated
