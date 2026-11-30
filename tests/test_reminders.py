from datetime import date, timedelta

import pytest

from app.auth import create_user
from app.plan_generator import build_session
from app.reminders import generate_reminders, list_reminders, mark_read
from app.sessions import save_session
from tests.helpers import preview_exercises, signup_and_login


TODAY = date(2026, 11, 21)


def save_session_days_ago(client, headers, days_ago):
    exercises = preview_exercises(client, headers)
    response = client.post(
        "/sessions",
        json={
            "planned_date": str(TODAY - timedelta(days=days_ago)),
            "exercises": exercises,
        },
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()["session_id"]


def make_user_with_session(conn, email, days_before_today, today):
    user_id = create_user(
        conn,
        email,
        "correct-horse-1",
        date(1990, 1, 1),
        "beginner",
        "general_exercise",
        "veg",
        today=today,
    )
    session = build_session(conn, user_id, "legs", 30)
    session_id = save_session(
        conn,
        user_id,
        today - timedelta(days=days_before_today),
        session,
    )
    return user_id, session_id


def reminder_actions(conn, user_id):
    return [item["action"] for item in list_reminders(conn, user_id)]


# Generation creates the current-stage reminder once per session and action.
def test_generate_reminders_is_idempotent_for_the_same_day(conn):
    user_id, _ = make_user_with_session(
        conn, "today-reminder@example.com", 0, TODAY
    )

    assert generate_reminders(conn, TODAY) == 1
    assert reminder_actions(conn, user_id) == ["gentle_remind"]
    assert generate_reminders(conn, TODAY) == 0
    assert reminder_actions(conn, user_id) == ["gentle_remind"]


# A later generation creates the newly current stage without removing the earlier one.
def test_generate_reminders_creates_next_stage(conn):
    user_id, _ = make_user_with_session(
        conn, "next-stage@example.com", 0, TODAY
    )

    assert generate_reminders(conn, TODAY) == 1
    assert generate_reminders(conn, TODAY + timedelta(days=1)) == 1
    assert reminder_actions(conn, user_id) == ["remind", "gentle_remind"]

# Generation uses each user's own threshold, not a hard-coded 2.
def test_generate_reminders_uses_the_users_threshold(conn):
    user_id, _ = make_user_with_session(conn, "patient@example.com", 2, TODAY)
    conn.execute(
        "UPDATE users SET missed_threshold_days = %s WHERE user_id = %s",
        (4, user_id),
    )
    conn.commit()

    assert generate_reminders(conn, TODAY) == 1
    assert reminder_actions(conn, user_id) == ["remind"]
# The first generation creates only the current stage, not earlier stages.
def test_generate_reminders_does_not_backfill_stages(conn):
    user_id, _ = make_user_with_session(
        conn, "no-backfill@example.com", 2, TODAY
    )

    assert generate_reminders(conn, TODAY) == 1
    assert reminder_actions(conn, user_id) == ["shorter_session"]


# Disabled reminders are excluded from generation.
def test_disabled_reminders_are_not_generated(conn):
    user_id, _ = make_user_with_session(
        conn, "disabled-before@example.com", 0, TODAY
    )
    conn.execute(
        "UPDATE users SET reminders_enabled = %s WHERE user_id = %s",
        (False, user_id),
    )
    conn.commit()

    assert generate_reminders(conn, TODAY) == 0
    assert reminder_actions(conn, user_id) == []
    assert conn.execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 0


# Disabling reminders hides any previously generated reminders from listing.
def test_disabled_reminders_are_not_listed(conn):
    user_id, _ = make_user_with_session(
        conn, "disabled-after@example.com", 0, TODAY
    )
    assert generate_reminders(conn, TODAY) == 1
    conn.execute(
        "UPDATE users SET reminders_enabled = %s WHERE user_id = %s",
        (False, user_id),
    )
    conn.commit()

    assert list_reminders(conn, user_id) == []


# Generation respects completion, future-date, and 14-day selection boundaries.
@pytest.mark.parametrize(
    "days_before_today, status, completed_at, expected_count, expected_actions",
    [
        (0, "completed", None, 0, []),
        (0, None, TODAY, 0, []),
        (-1, None, None, 0, []),
        (15, None, None, 0, []),
        (14, None, None, 1, ["adjust_plan"]),
    ],
)
def test_generate_reminders_filters_ineligible_sessions(
    conn,
    days_before_today,
    status,
    completed_at,
    expected_count,
    expected_actions,
):
    user_id, session_id = make_user_with_session(
        conn,
        f"eligibility-{days_before_today}-{status}-{completed_at}@example.com",
        days_before_today,
        TODAY,
    )
    if status is not None:
        conn.execute(
            "UPDATE workout_sessions SET status = %s WHERE session_id = %s",
            (status, session_id),
        )
    if completed_at is not None:
        conn.execute(
            "UPDATE workout_sessions SET completed_at = %s WHERE session_id = %s",
            (completed_at, session_id),
        )
    if status is not None or completed_at is not None:
        conn.commit()

    assert generate_reminders(conn, TODAY) == expected_count
    assert reminder_actions(conn, user_id) == expected_actions


# Unread listing excludes read rows while the full listing retains them.
def test_unread_only_lists_only_unread_reminders(conn):
    user_id, _ = make_user_with_session(
        conn, "unread-reminders@example.com", 0, TODAY
    )
    assert generate_reminders(conn, TODAY) == 1
    assert generate_reminders(conn, TODAY + timedelta(days=1)) == 1
    reminders = list_reminders(conn, user_id)
    assert len(reminders) == 2
    assert mark_read(conn, user_id, reminders[0]["reminder_id"]) is True

    unread = list_reminders(conn, user_id, unread_only=True)
    all_reminders = list_reminders(conn, user_id)

    assert [item["action"] for item in unread] == ["gentle_remind"]
    assert [item["action"] for item in all_reminders] == [
        "remind",
        "gentle_remind",
    ]


# Only the owner can mark an unread reminder as read, and repeated reads are false.
def test_mark_read_enforces_ownership_and_unread_state(conn):
    user_a, session_id = make_user_with_session(
        conn, "read-owner@example.com", 0, TODAY
    )
    user_b = create_user(
        conn,
        "read-other@example.com",
        "correct-horse-1",
        date(1990, 1, 1),
        "beginner",
        "general_exercise",
        "veg",
        today=TODAY,
    )
    assert generate_reminders(conn, TODAY) == 1
    reminder_id = conn.execute(
        "SELECT reminder_id FROM reminders WHERE session_id = %s",
        (session_id,),
    ).fetchone()[0]

    assert mark_read(conn, user_b, reminder_id) is False
    assert list_reminders(conn, user_a)[0]["read_at"] is None
    assert mark_read(conn, user_a, reminder_id) is True
    assert mark_read(conn, user_a, reminder_id) is False


# The API lists only caller-owned reminders and hides non-owned or already-read IDs.
def test_reminder_api_enforces_ownership_and_marks_read(client, conn):
    _, headers_a = signup_and_login(client, "api-reminder-owner@example.com")
    _, headers_b = signup_and_login(client, "api-reminder-other@example.com")
    session_a = save_session_days_ago(client, headers_a, 0)
    session_b = save_session_days_ago(client, headers_b, 0)
    assert generate_reminders(conn, TODAY) == 2
    reminder_a = conn.execute(
        "SELECT reminder_id FROM reminders WHERE session_id = %s",
        (session_a,),
    ).fetchone()[0]

    reminders_a = client.get("/me/reminders", headers=headers_a)
    reminders_b = client.get("/me/reminders", headers=headers_b)
    assert reminders_a.status_code == 200
    assert reminders_b.status_code == 200
    assert len(reminders_a.json()) == 1
    assert len(reminders_b.json()) == 1
    assert reminders_a.json()[0]["session_id"] == session_a
    assert reminders_b.json()[0]["session_id"] == session_b
    assert reminders_a.json()[0]["message"] == (
        "Your workout is planned for today. Ready when you are."
    )

    foreign = client.post(
        f"/me/reminders/{reminder_a}/read", headers=headers_b
    )
    owned = client.post(
        f"/me/reminders/{reminder_a}/read", headers=headers_a
    )
    already_read = client.post(
        f"/me/reminders/{reminder_a}/read", headers=headers_a
    )

    assert foreign.status_code == 404
    assert owned.status_code == 200
    assert owned.json() == {"read": True}
    assert already_read.status_code == 404


# Reminder endpoints require a valid access token.
@pytest.mark.parametrize(
    "method, path",
    [
        ("GET", "/me/reminders"),
        ("POST", "/me/reminders/1/read"),
    ],
)
def test_reminder_api_requires_token(client, method, path):
    response = client.request(method, path)
    assert response.status_code == 401


# The job covers sessions already marked 'missed', not only 'planned'.
def test_missed_status_is_treated_like_planned(conn):
    user_id, session_id = make_user_with_session(
        conn, "missed-status@example.com", 1, TODAY
    )
    conn.execute(
        "UPDATE workout_sessions SET status = %s WHERE session_id = %s",
        ("missed", session_id),
    )
    conn.commit()

    assert generate_reminders(conn, TODAY) == 1
    assert reminder_actions(conn, user_id) == ["remind"]
