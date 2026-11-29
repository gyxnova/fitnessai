def signup_and_login(client, email, password="correct-horse-1", dob="1990-01-01"):
    signup = client.post(
        "/auth/signup",
        json={
            "email": email,
            "password": password,
            "date_of_birth": dob,
            "fitness_level": "beginner",
            "goal": "general_exercise",
            "diet_type": "veg",
        },
    )
    assert signup.status_code == 201
    user_id = signup.json()["user_id"]
    login = client.post(
        "/auth/login",
        data={"username": email, "password": password},
    )
    assert login.status_code == 200
    return user_id, {"Authorization": f"Bearer {login.json()['access_token']}"}


def preview_exercises(client, headers, area="legs", minutes=30):
    response = client.post(
        "/plans/preview",
        json={"area": area, "minutes_available": minutes},
        headers=headers,
    )
    assert response.status_code == 200
    return [
        {
            "exercise_id": item["exercise_id"],
            "planned_minutes": item["planned_minutes"],
        }
        for item in response.json()["exercises"]
    ]
