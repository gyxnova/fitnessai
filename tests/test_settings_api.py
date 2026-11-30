from datetime import date, timedelta

import pytest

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


# The default threshold selects the expected current reminder stage.
@pytest.mark.parametrize(
    "days_ago, expected_action",
    [
        (0, "gentle_remind"),
        (1, "remind"),
        (2, "shorter_session"),
        (3, "adjust_plan"),
        (4, "adjust_plan"),
    ],
)
def test_next_action_uses_default_threshold(client, days_ago, expected_action):
    _, headers = signup_and_login(client, f"default-action-{days_ago}@example.com")
    session_id = save_session_days_ago(client, headers, days_ago)

    response = client.get(
        f"/sessions/{session_id}/next-action", headers=headers
    )

    assert response.status_code == 200
    assert response.json() == {
        "action": expected_action,
        "days_late": days_ago,
    }


# A changed threshold moves the shorter-session stage.
@pytest.mark.parametrize(
    "days_ago, expected_action",
    [
        (2, "remind"),
        (3, "remind"),
        (4, "shorter_session"),
        (5, "adjust_plan"),
    ],
)
def test_next_action_uses_updated_threshold(client, days_ago, expected_action):
    _, headers = signup_and_login(client, f"updated-action-{days_ago}@example.com")
    settings = client.put(
        "/me/settings",
        json={"missed_threshold_days": 4, "reminders_enabled": True},
        headers=headers,
    )
    assert settings.status_code == 200
    session_id = save_session_days_ago(client, headers, days_ago)

    response = client.get(
        f"/sessions/{session_id}/next-action", headers=headers
    )

    assert response.status_code == 200
    assert response.json() == {
        "action": expected_action,
        "days_late": days_ago,
    }


# Future sessions have no action and report zero days late.
def test_next_action_for_future_session(client):
    _, headers = signup_and_login(client, "future-action@example.com")
    session_id = save_session_days_ago(client, headers, -1)

    response = client.get(
        f"/sessions/{session_id}/next-action", headers=headers
    )

    assert response.status_code == 200
    assert response.json() == {"action": "none", "days_late": 0}


# Completed sessions have no action, regardless of how late they were planned.
def test_completed_session_has_no_next_action(client, conn):
    _, headers = signup_and_login(client, "completed-action@example.com")
    session_id = save_session_days_ago(client, headers, 10)
    conn.execute(
        "UPDATE workout_sessions SET status = %s WHERE session_id = %s",
        ("completed", session_id),
    )
    conn.commit()

    response = client.get(
        f"/sessions/{session_id}/next-action", headers=headers
    )

    assert response.status_code == 200
    assert response.json() == {"action": "none", "days_late": 10}


# Session ownership hides a foreign session identically to a missing one.
def test_next_action_hides_sessions_owned_by_another_user(client):
    _, headers_a = signup_and_login(client, "next-owner@example.com")
    _, headers_b = signup_and_login(client, "next-other@example.com")
    session_id = save_session_days_ago(client, headers_a, 1)

    foreign = client.get(
        f"/sessions/{session_id}/next-action", headers=headers_b
    )
    missing = client.get(
        "/sessions/999999/next-action", headers=headers_b
    )

    assert foreign.status_code == 404
    assert foreign.json() == missing.json()


# Settings persist per user and new users receive the documented defaults.
def test_settings_are_saved_per_user(client):
    _, headers_a = signup_and_login(client, "settings-owner@example.com")
    _, headers_b = signup_and_login(client, "settings-other@example.com")
    defaults = {"missed_threshold_days": 2, "reminders_enabled": True}

    assert client.get("/me/settings", headers=headers_a).json() == defaults
    updated = {"missed_threshold_days": 7, "reminders_enabled": False}
    response = client.put("/me/settings", json=updated, headers=headers_a)
    assert response.status_code == 200
    assert response.json() == updated
    assert client.get("/me/settings", headers=headers_a).json() == updated
    assert client.get("/me/settings", headers=headers_b).json() == defaults


# Invalid settings are rejected without changing the saved values.
@pytest.mark.parametrize(
    "body",
    [
        {"missed_threshold_days": 0, "reminders_enabled": True},
        {"missed_threshold_days": 15, "reminders_enabled": True},
        {"missed_threshold_days": "3", "reminders_enabled": True},
        {"missed_threshold_days": True, "reminders_enabled": True},
        {"missed_threshold_days": 3, "reminders_enabled": "yes"},
        {"missed_threshold_days": 3},
        {
            "missed_threshold_days": 3,
            "reminders_enabled": True,
            "user_id": 1,
        },
    ],
)
def test_invalid_settings_do_not_change_saved_values(client, body):
    _, headers = signup_and_login(client, "invalid-settings@example.com")
    defaults = {"missed_threshold_days": 2, "reminders_enabled": True}

    response = client.put("/me/settings", json=body, headers=headers)

    assert response.status_code == 422
    assert client.get("/me/settings", headers=headers).json() == defaults


# Settings and next-action endpoints require a valid access token.
@pytest.mark.parametrize(
    "method, path, body",
    [
        ("GET", "/me/settings", None),
        (
            "PUT",
            "/me/settings",
            {"missed_threshold_days": 2, "reminders_enabled": True},
        ),
        ("GET", "/sessions/1/next-action", None),
    ],
)
def test_settings_and_next_action_require_token(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401


# completed_at alone marks a session as done, even if status still says planned.
def test_completed_at_alone_means_no_next_action(client, conn):
    _, headers = signup_and_login(client, "completed-at@example.com")
    session_id = save_session_days_ago(client, headers, 3)
    conn.execute(
        "UPDATE workout_sessions SET completed_at = %s WHERE session_id = %s",
        (TODAY, session_id),
    )
    conn.commit()

    response = client.get(f"/sessions/{session_id}/next-action", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"action": "none", "days_late": 3}