from tests.helpers import signup_and_login
from fastapi.testclient import TestClient
from app.main import app, get_conn
import pytest



class FailOnConfirm:
    """Wraps the real connection; raises when the confirm UPDATE runs."""

    def __init__(self, real):
        self._real = real

    def execute(self, query, params=None):
        if "SET allergies_confirmed" in query:
            raise RuntimeError("simulated failure")
        return self._real.execute(query, params)

    def __getattr__(self, name):  # commit, rollback and the rest go to the real one
        return getattr(self._real, name)


def test_recipes_blocked_until_allergies_confirmed(client):
    _, headers = signup_and_login(client, "new@example.com")

    # act: ask for recipes before confirming anything
    response = client.get("/recipes/safe", headers=headers)
    assert response.status_code == 409        

    # confirm "I have no allergies"
    response = client.put("/me/allergies", json={"allergens": []}, headers=headers)
    assert response.status_code == 200

    # act again: now it should work
    response = client.get("/recipes/safe", headers=headers)
    assert response.status_code == 200
    names = sorted(item["dish_name"] for item in response.json())
    assert names == ["Aloo paratha", "Chana masala", "Idli", "Palak paneer",
                 "Paneer bhurji", "Peanut chutney", "Peanut chutney sandwich",
                 "Peanut rice", "Poha", "Rajma chawal", "Shahi paneer",
                 "Til aloo", "Vegetable upma"]

def test_allergies_are_deduplicated_sorted_and_replaced(client):
    _, headers = signup_and_login(client, "allergy@example.com")

    # send a duplicate on purpose, in unsorted order
    response = client.put(
        "/me/allergies",
        json={"allergens": ["peanut", "milk", "peanut"]},
        headers=headers,
    )
    assert response.status_code == 200
    assert response.json() == {"allergens": ["milk", "peanut"], "confirmed": True}

    # the stored list matches what the PUT returned
    response = client.get("/me/allergies", headers=headers)
    assert response.status_code == 200
    assert response.json()["allergens"] == ["milk", "peanut"]

    # with both allergens, which veg recipes are left?
    response = client.get("/recipes/safe", headers=headers)
    assert response.status_code == 200
    names = sorted(item["dish_name"] for item in response.json())
    assert names == ["Aloo paratha", "Chana masala", "Idli", "Poha",
                 "Rajma chawal", "Til aloo", "Vegetable upma"]

    # a second PUT must REPLACE the list, not add to it
    response = client.put(
        "/me/allergies", json={"allergens": ["peanut"]}, headers=headers
    )
    assert response.status_code == 200
    response = client.get("/recipes/safe", headers=headers)
    names = sorted(item["dish_name"] for item in response.json())
    assert names == ["Aloo paratha", "Chana masala", "Idli", "Palak paneer",
                 "Paneer bhurji", "Poha", "Rajma chawal", "Shahi paneer",
                 "Til aloo", "Vegetable upma"]

def test_allergy_update_rolls_back_on_failure(client, conn):
    user_id, headers = signup_and_login(client, "rollback@example.com")
    client.put("/me/allergies", json={"allergens": ["milk"]}, headers=headers)  # the old list

    original = app.dependency_overrides[get_conn]

    def failing_conn():
        yield FailOnConfirm(conn)

    app.dependency_overrides[get_conn] = failing_conn
    with TestClient(app, raise_server_exceptions=False) as error_client:
        response = error_client.put(
            "/me/allergies", json={"allergens": ["peanut"]}, headers=headers
        )
    app.dependency_overrides[get_conn] = original

    assert response.status_code == 500
    rows = conn.execute(
        "SELECT allergen FROM user_allergies WHERE user_id = %s", (user_id,)
    ).fetchall()
    assert [row[0] for row in rows] == ["milk"]

class FailOnCommit:
    """Wraps the real connection; commit always fails."""

    def __init__(self, real):
        self._real = real

    def commit(self):
        raise RuntimeError("simulated failure")

    def __getattr__(self, name):  # execute, rollback and the rest go to the real one
        return getattr(self._real, name)

def test_failed_commit_leaves_no_trace(client, conn):
    user_id, headers = signup_and_login(client, "nocommit@example.com")  # brand new, unconfirmed

    original = app.dependency_overrides[get_conn]

    def failing_conn():
        yield FailOnCommit(conn)

    app.dependency_overrides[get_conn] = failing_conn
    try:
        with TestClient(app, raise_server_exceptions=False) as error_client:
            response = error_client.put(
                "/me/allergies", json={"allergens": ["peanut"]}, headers=headers
            )
    finally:
        app.dependency_overrides[get_conn] = original

    assert response.status_code == 500
    rows = conn.execute(
        "SELECT allergen FROM user_allergies WHERE user_id = %s", (user_id,)
    ).fetchall()
    assert rows == []
    confirmed = conn.execute(
        "SELECT allergies_confirmed FROM users WHERE user_id = %s", (user_id,)
    ).fetchone()[0]
    assert confirmed is False
    assert client.get("/recipes/safe", headers=headers).status_code == 409

def test_equipment_changes_the_preview(client):
    _, headers = signup_and_login(client, "gear@example.com")

    def arms_names():
        response = client.post(
            "/plans/preview",
            json={"area": "arms", "minutes_available": 60},
            headers=headers,
        )
        assert response.status_code == 200
        return {item["name"] for item in response.json()["exercises"]}

    before = arms_names()
    assert "Light dumbbell curls" not in before        # owns nothing yet

    response = client.put(
        "/me/equipment", json={"equipment": ["dumbbells"]}, headers=headers
    )
    assert response.status_code == 200
    assert response.json() == {"equipment": ["dumbbells"]}

    with_dumbbells = arms_names()
    assert "Light dumbbell curls" in with_dumbbells    # dumbbells unlock it

    response = client.put("/me/equipment", json={"equipment": []}, headers=headers)
    assert response.status_code == 200
    assert arms_names() == before   
    

@pytest.mark.parametrize("body", [
    {"allergens": ["gluten"]},           # not in the allowed list
    {"allergens": [], "extra": 1},       # unknown field
    {"allergens": [], "user_id": 1},     # the client must never send an id
    {"allergens": ["peanut"] * 10},      # more than 9 items
])
def test_allergies_reject_bad_input_and_change_nothing(client, body):
    _, headers = signup_and_login(client, "bad@example.com")
    client.put("/me/allergies", json={"allergens": ["milk"]}, headers=headers)

    response = client.put("/me/allergies", json=body, headers=headers)
    assert response.status_code == 422
    assert "gluten" not in response.text      # rejected input is never echoed back

    response = client.get("/me/allergies", headers=headers)
    assert response.json() == {"allergens": ["milk"], "confirmed": True}

@pytest.mark.parametrize("method, path, body", [
    ("GET", "/me/allergies", None),
    ("PUT", "/me/allergies", {"allergens": []}),
    ("GET", "/me/equipment", None),
    ("PUT", "/me/equipment", {"equipment": []}),
    ("GET", "/recipes/safe", None),
])
def test_profile_endpoints_require_a_token(client, method, path, body):
    response = client.request(method, path, json=body)
    assert response.status_code == 401

def test_users_cannot_see_or_change_each_others_profile(client):
    _, headers_a = signup_and_login(client, "a@example.com")
    _, headers_b = signup_and_login(client, "b@example.com")

    client.put("/me/allergies", json={"allergens": ["peanut"]}, headers=headers_a)
    client.put("/me/equipment", json={"equipment": ["dumbbells"]}, headers=headers_a)

    # B starts from a clean slate
    response = client.get("/me/allergies", headers=headers_b)
    assert response.json() == {"allergens": [], "confirmed": False}
    response = client.get("/me/equipment", headers=headers_b)
    assert response.json() == {"equipment": []}
    assert client.get("/recipes/safe", headers=headers_b).status_code == 409

    # B writes something, and A is unaffected
    client.put("/me/allergies", json={"allergens": ["milk"]}, headers=headers_b)
    response = client.get("/me/allergies", headers=headers_a)
    assert response.json() == {"allergens": ["peanut"], "confirmed": True}                       # back to the start