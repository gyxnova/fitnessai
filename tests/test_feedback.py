import pytest
from fastapi.testclient import TestClient

from app.main import app, get_conn
from tests.helpers import preview_exercises, signup_and_login


class FailOnCommit:
    """Wraps the real connection; commit always fails."""

    def __init__(self, real):
        self._real = real

    def commit(self):
        raise RuntimeError("simulated failure")

    def __getattr__(self, name):
        return getattr(self._real, name)


def save_session_via_api(client, headers):
    """Preview a plan and save it; return the session id and its exercises."""
    exercises = preview_exercises(client, headers)
    response = client.post(
        "/sessions",
        json={"planned_date": "2026-11-20", "exercises": exercises},
        headers=headers,
    )
    assert response.status_code == 201
    return response.json()["session_id"], exercises


def feedback_url(session_id, exercise_id):
    return f"/sessions/{session_id}/exercises/{exercise_id}/feedback"


# 1. A 'completed' answer is stored and sets the exercise's completed flag.
def test_completed_feedback_is_stored_and_sets_the_flag(client, conn):
    _, headers = signup_and_login(client, "fb-complete@example.com")
    session_id, exercises = save_session_via_api(client, headers)
    exercise_id = exercises[0]["exercise_id"]

    response = client.post(
        feedback_url(session_id, exercise_id),
        json={"outcome": "completed"},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json() == {"outcome": "completed"}

    row = conn.execute(
        "SELECT outcome FROM exercise_feedback WHERE session_id = %s AND exercise_id = %s",
        (session_id, exercise_id),
    ).fetchone()
    assert row == ("completed",)
    flag = conn.execute(
        "SELECT completed FROM session_exercises WHERE session_id = %s AND exercise_id = %s",
        (session_id, exercise_id),
    ).fetchone()[0]
    assert flag is True


# 2. Changing an answer updates the same row and clears the flag.
def test_feedback_can_be_changed(client, conn):
    _, headers = signup_and_login(client, "fb-change@example.com")
    session_id, exercises = save_session_via_api(client, headers)
    url = feedback_url(session_id, exercises[0]["exercise_id"])

    client.post(url, json={"outcome": "completed"}, headers=headers)
    response = client.post(url, json={"outcome": "skipped"}, headers=headers)
    assert response.status_code == 200

    rows = conn.execute(
        "SELECT outcome FROM exercise_feedback WHERE session_id = %s",
        (session_id,),
    ).fetchall()
    assert rows == [("skipped",)]
    flag = conn.execute(
        "SELECT completed FROM session_exercises WHERE session_id = %s AND exercise_id = %s",
        (session_id, exercises[0]["exercise_id"]),
    ).fetchone()[0]
    assert flag is False


# 3. A session with feedback can no longer be edited or reverted.
def test_feedback_locks_the_session_for_edits(client):
    _, headers = signup_and_login(client, "fb-lock@example.com")
    session_id, exercises = save_session_via_api(client, headers)
    client.post(
        feedback_url(session_id, exercises[0]["exercise_id"]),
        json={"outcome": "completed"},
        headers=headers,
    )

    update = client.put(
        f"/sessions/{session_id}", json={"exercises": exercises}, headers=headers
    )
    revert = client.post(f"/sessions/{session_id}/revert/1", headers=headers)
    versions = client.get(f"/sessions/{session_id}/versions", headers=headers)

    assert update.status_code == 409
    assert revert.status_code == 409
    assert len(versions.json()) == 1


# 4. Foreign and unknown sessions look identical; an exercise outside the session is rejected.
def test_feedback_hides_foreign_sessions_and_unknown_exercises(client, conn):
    _, headers_a = signup_and_login(client, "fb-owner@example.com")
    _, headers_b = signup_and_login(client, "fb-other@example.com")
    session_id, exercises = save_session_via_api(client, headers_a)
    exercise_id = exercises[0]["exercise_id"]

    foreign = client.post(
        feedback_url(session_id, exercise_id),
        json={"outcome": "completed"},
        headers=headers_b,
    )
    missing = client.post(
        feedback_url(999999, exercise_id),
        json={"outcome": "completed"},
        headers=headers_b,
    )
    assert foreign.status_code == 404
    assert foreign.json() == missing.json()

    not_in_session = client.post(
        feedback_url(session_id, 999999),
        json={"outcome": "completed"},
        headers=headers_a,
    )
    assert not_in_session.status_code == 404

    count = conn.execute("SELECT COUNT(*) FROM exercise_feedback").fetchone()[0]
    assert count == 0



# 5. Bad bodies are rejected and nothing is saved.
@pytest.mark.parametrize("body", [
    {"outcome": "done"},
    {},
    {"outcome": "completed", "extra": 1},
    {"outcome": "completed", "user_id": 1},
])
def test_feedback_rejects_bad_bodies(client, conn, body):
    _, headers = signup_and_login(client, "fb-bad@example.com")
    session_id, exercises = save_session_via_api(client, headers)

    response = client.post(
        feedback_url(session_id, exercises[0]["exercise_id"]),
        json=body,
        headers=headers,
    )
    assert response.status_code == 422
    count = conn.execute("SELECT COUNT(*) FROM exercise_feedback").fetchone()[0]
    assert count == 0


# 6. Feedback needs a login.
def test_feedback_requires_a_token(client):
    response = client.post(feedback_url(1, 1), json={"outcome": "completed"})
    assert response.status_code == 401


# 7. A failed commit leaves no row and no flag change.
def test_failed_commit_leaves_no_feedback(client, conn):
    _, headers = signup_and_login(client, "fb-rollback@example.com")
    session_id, exercises = save_session_via_api(client, headers)
    exercise_id = exercises[0]["exercise_id"]
    original = app.dependency_overrides[get_conn]

    def failing_conn():
        yield FailOnCommit(conn)

    app.dependency_overrides[get_conn] = failing_conn
    try:
        with TestClient(app, raise_server_exceptions=False) as error_client:
            response = error_client.post(
                feedback_url(session_id, exercise_id),
                json={"outcome": "completed"},
                headers=headers,
            )
    finally:
        app.dependency_overrides[get_conn] = original

    assert response.status_code == 500
    count = conn.execute("SELECT COUNT(*) FROM exercise_feedback").fetchone()[0]
    assert count == 0
    flag = conn.execute(
        "SELECT completed FROM session_exercises WHERE session_id = %s AND exercise_id = %s",
        (session_id, exercise_id),
    ).fetchone()[0]
    assert flag is False