from app.chat import reply
from tests.helpers import signup_and_login


DAY = "2026-11-21"
CONTEXT = {"body": None, "food_total": 0, "streak": 0, "exercises": [("Squats", ["legs"])]}


def test_food_log_is_private_and_totalled(client):
    _, mine = signup_and_login(client, "a@example.com")
    _, other = signup_and_login(client, "b@example.com")
    created = client.post("/me/food", json={"day": DAY, "item": "Poha", "calories": 270}, headers=mine)
    assert created.status_code == 201
    entry = created.json()["food_log_id"]

    assert client.get("/me/food", headers=mine).json()["total"] == 270
    assert client.get("/me/food", headers=other).json()["total"] == 0
    assert client.delete(f"/me/food/{entry}", headers=other).status_code == 404
    assert client.delete(f"/me/food/{entry}", headers=mine).status_code == 204


def test_food_log_rejects_other_dates_and_bad_values(client):
    _, headers = signup_and_login(client, "a@example.com")
    for body in (
        {"day": "2026-01-01", "item": "Poha", "calories": 270},
        {"day": DAY, "item": "   ", "calories": 270},
        {"day": DAY, "item": "Poha", "calories": 0},
    ):
        assert client.post("/me/food", json=body, headers=headers).status_code == 422


def test_body_log_keeps_one_entry_per_day(client):
    _, headers = signup_and_login(client, "a@example.com")
    for weight in (60.5, 61):
        client.put("/me/body", json={"day": DAY, "weight_kg": weight, "height_cm": 165}, headers=headers)
    history = client.get("/me/body", headers=headers).json()
    assert [row["weight_kg"] for row in history] == [61.0]


def test_chat_needs_login_and_answers(client):
    assert client.post("/chat", json={"day": DAY, "message": "hi"}).status_code == 401
    _, headers = signup_and_login(client, "a@example.com")
    assert client.get("/chat", headers=headers).json()["messages"]
    answer = client.post("/chat", json={"day": DAY, "message": "leg exercises"}, headers=headers)
    assert "fit your level" in answer.json()["reply"]


def test_chat_band_and_safety_replies():
    assert "anchor" in reply("I have a resistance band, what for arms?", CONTEXT)
    assert "14416" in reply("I have been starving myself, how many calories?", CONTEXT)
    assert "kcal" not in reply("I have been starving myself, how many calories?", CONTEXT)
    assert "14416" in reply("I want to die", CONTEXT)
    assert "stop the exercise" in reply("my knee hurts when I squat", CONTEXT)
