from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_conn
from app.reminders import generate_reminders, list_reminders
from app.sessions import complete_session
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


class FailOnCommit:
    """Wraps the real connection; commit always fails."""

    def __init__(self, real):
        self._real = real

    def commit(self):
        raise RuntimeError("simulated failure")

    def __getattr__(self, name):
        return getattr(self._real, name)


# Completion changes a planned session's status.
def test_completing_a_planned_session(client):
    _, headers = signup_and_login(client, "complete-planned@example.com")
    session_id = save_session_days_ago(client, headers, 0)

    response = client.post(
        f"/sessions/{session_id}/complete", headers=headers
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "completed",
        "newly_completed": True,
    }
    session = client.get(f"/sessions/{session_id}", headers=headers)
    assert session.json()["status"] == "completed"


# Completion records its date without changing versions or exercises.
def test_completion_preserves_date_versions_and_exercises(client, conn):
    _, headers = signup_and_login(client, "complete-values@example.com")
    session_id = save_session_days_ago(client, headers, 3)
    before = client.get(f"/sessions/{session_id}", headers=headers).json()

    response = client.post(
        f"/sessions/{session_id}/complete", headers=headers
    )

    assert response.status_code == 200
    stored = conn.execute(
        """
        SELECT status, completed_at
        FROM workout_sessions
        WHERE session_id = %s
        """,
        (session_id,),
    ).fetchone()
    assert stored == ("completed", date(2026, 11, 21))
    versions = client.get(
        f"/sessions/{session_id}/versions", headers=headers
    )
    assert len(versions.json()) == 1
    after = client.get(f"/sessions/{session_id}", headers=headers).json()
    assert after["exercises"] == before["exercises"]


# Repeating completion does not overwrite the original completion date.
def test_second_completion_is_a_no_op(client, conn):
    _, headers = signup_and_login(client, "complete-again@example.com")
    session_id = save_session_days_ago(client, headers, 0)
    first = client.post(
        f"/sessions/{session_id}/complete", headers=headers
    )
    assert first.status_code == 200

    conn.execute(
        """
        UPDATE workout_sessions
        SET completed_at = %s
        WHERE session_id = %s
        """,
        (date(2026, 11, 19), session_id),
    )
    conn.commit()
    second = client.post(
        f"/sessions/{session_id}/complete", headers=headers
    )

    assert second.status_code == 200
    assert second.json() == {
        "status": "completed",
        "newly_completed": False,
    }
    stored_date = conn.execute(
        "SELECT completed_at FROM workout_sessions WHERE session_id = %s",
        (session_id,),
    ).fetchone()[0]
    assert stored_date == date(2026, 11, 19)


# A completed session rejects edits and reverts without adding a version.
def test_completed_session_is_locked(client):
    _, headers = signup_and_login(client, "complete-locked@example.com")
    exercises = preview_exercises(client, headers)
    response = client.post(
        "/sessions",
        json={"planned_date": str(TODAY), "exercises": exercises},
        headers=headers,
    )
    assert response.status_code == 201
    session_id = response.json()["session_id"]
    assert client.post(
        f"/sessions/{session_id}/complete", headers=headers
    ).status_code == 200

    update = client.put(
        f"/sessions/{session_id}",
        json={"exercises": exercises},
        headers=headers,
    )
    revert = client.post(
        f"/sessions/{session_id}/revert/1", headers=headers
    )
    versions = client.get(
        f"/sessions/{session_id}/versions", headers=headers
    )

    assert update.status_code == 409
    assert revert.status_code == 409
    assert len(versions.json()) == 1


# Completion prevents later reminder stages while retaining existing reminders.
def test_completed_session_stops_reminders(client, conn):
    user_id, headers = signup_and_login(client, "complete-reminder@example.com")
    session_id = save_session_days_ago(client, headers, 0)
    assert generate_reminders(conn, TODAY) == 1

    response = client.post(
        f"/sessions/{session_id}/complete", headers=headers
    )
    assert response.status_code == 200
    assert generate_reminders(conn, TODAY + timedelta(days=1)) == 0
    assert [
        reminder["action"] for reminder in list_reminders(conn, user_id)
    ] == ["gentle_remind"]


# Completing a late session changes its next action to none.
def test_next_action_after_completion(client):
    _, headers = signup_and_login(client, "complete-next-action@example.com")
    session_id = save_session_days_ago(client, headers, 3)

    before = client.get(
        f"/sessions/{session_id}/next-action", headers=headers
    )
    assert before.json() == {"action": "adjust_plan", "days_late": 3}
    complete = client.post(
        f"/sessions/{session_id}/complete", headers=headers
    )
    assert complete.status_code == 200

    after = client.get(
        f"/sessions/{session_id}/next-action", headers=headers
    )
    assert after.json() == {"action": "none", "days_late": 3}


# Sessions already marked missed can still be completed.
def test_missed_session_can_be_completed(client, conn):
    _, headers = signup_and_login(client, "complete-missed@example.com")
    session_id = save_session_days_ago(client, headers, 1)
    conn.execute(
        "UPDATE workout_sessions SET status = %s WHERE session_id = %s",
        ("missed", session_id),
    )
    conn.commit()

    response = client.post(
        f"/sessions/{session_id}/complete", headers=headers
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "completed",
        "newly_completed": True,
    }


# Completing a future-planned session records today's date, not its planned date.
def test_future_session_completion_records_today(client, conn):
    _, headers = signup_and_login(client, "complete-future@example.com")
    session_id = save_session_days_ago(client, headers, -1)

    response = client.post(
        f"/sessions/{session_id}/complete", headers=headers
    )

    assert response.status_code == 200
    assert response.json()["newly_completed"] is True
    completed_at = conn.execute(
        "SELECT completed_at FROM workout_sessions WHERE session_id = %s",
        (session_id,),
    ).fetchone()[0]
    assert completed_at == date(2026, 11, 21)


# Completion hides foreign sessions exactly like nonexistent sessions.
def test_completion_enforces_ownership(client, conn):
    _, headers_a = signup_and_login(client, "complete-owner@example.com")
    _, headers_b = signup_and_login(client, "complete-other@example.com")
    session_id = save_session_days_ago(client, headers_a, 0)

    foreign = client.post(
        f"/sessions/{session_id}/complete", headers=headers_b
    )
    missing = client.post("/sessions/999999/complete", headers=headers_b)
    stored = conn.execute(
        """
        SELECT status, completed_at
        FROM workout_sessions
        WHERE session_id = %s
        """,
        (session_id,),
    ).fetchone()

    assert foreign.status_code == 404
    assert foreign.json() == missing.json()
    assert stored == ("planned", None)


# Completion requires authentication.
def test_completion_requires_a_token(client):
    response = client.post("/sessions/1/complete")

    assert response.status_code == 401


# A failed commit rolls back completion and returns a safe server error.
def test_completion_rolls_back_on_commit_failure(client, conn):
    _, headers = signup_and_login(client, "complete-rollback@example.com")
    session_id = save_session_days_ago(client, headers, 0)
    original = app.dependency_overrides[get_conn]

    def failing_conn():
        yield FailOnCommit(conn)

    app.dependency_overrides[get_conn] = failing_conn
    try:
        with TestClient(app, raise_server_exceptions=False) as error_client:
            response = error_client.post(
                f"/sessions/{session_id}/complete", headers=headers
            )
    finally:
        app.dependency_overrides[get_conn] = original

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    stored = conn.execute(
        """
        SELECT status, completed_at
        FROM workout_sessions
        WHERE session_id = %s
        """,
        (session_id,),
    ).fetchone()
    assert stored == ("planned", None)


# The function checks ownership, missing IDs, and repeat completion directly.
def test_complete_session_function_checks_owner_and_state(client, conn):
    user_id, headers = signup_and_login(client, "complete-function@example.com")
    other_user_id, _ = signup_and_login(
        client, "complete-function-other@example.com"
    )
    session_id = save_session_days_ago(client, headers, 0)

    with pytest.raises(LookupError):
        complete_session(conn, session_id, other_user_id, TODAY)
    with pytest.raises(LookupError):
        complete_session(conn, 999999, user_id, TODAY)
    assert complete_session(conn, session_id, user_id, TODAY) is True
    assert complete_session(conn, session_id, user_id, TODAY) is False
