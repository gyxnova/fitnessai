from collections.abc import Callable, Generator
from datetime import date
import logging
from pathlib import Path
import re
from typing import Annotated, Literal


from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from app.auth import (
    EmailTakenError,
    authenticate,
    create_access_token,
    create_user,
    decode_access_token,
)
from app.chat import nudges, reply
from app.db import get_connection
from app.exercises import safe_exercises
from app.missed_workout import next_action
from app.plan_generator import build_full_body_session, build_session
from app.recipes import allergies_confirmed, safe_recipes
from app.reminders import list_reminders, mark_read
from app.sessions import (
    SessionLockedError,
    complete_session,
    get_session,
    list_versions,
    record_feedback,
    revert_session,
    save_session,
    update_session,
)
from app.tracking import add_food, body_history, delete_food, food_day, save_body, streak


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=10, max_length=128)
    date_of_birth: date
    fitness_level: Literal["beginner", "intermediate", "advanced"]
    goal: Literal["lose_weight", "gain_weight", "general_exercise"]
    diet_type: Literal["veg", "non_veg"]


class AllergyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allergens: list[
        Literal[
            "peanut",
            "tree_nut",
            "milk",
            "egg",
            "soy",
            "wheat",
            "fish",
            "shellfish",
            "sesame",
        ]
    ] = Field(max_length=9)


class EquipmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    equipment: list[Literal["dumbbells", "mat", "resistance band", "barbell"]] = (
        Field(max_length=4)
    )


class PlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    area: Literal["legs", "chest", "back", "shoulders", "arms", "core", "full_body"]
    minutes_available: int = Field(ge=1, le=240)


class ExerciseItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exercise_id: int = Field(gt=0)
    planned_minutes: Annotated[StrictInt, Field(ge=1, le=240)]


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    planned_date: date
    exercises: list[ExerciseItem] = Field(min_length=1, max_length=20)


class UpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    exercises: list[ExerciseItem] = Field(min_length=1, max_length=20)


class FeedbackRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["completed", "skipped"]


class SettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    missed_threshold_days: Annotated[StrictInt, Field(ge=1, le=14)]
    reminders_enabled: StrictBool


class FoodRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date
    item: str = Field(min_length=1, max_length=80)
    calories: Annotated[StrictInt, Field(ge=1, le=3000)]


class BodyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date
    weight_kg: float = Field(ge=30, le=250)
    height_cm: Annotated[StrictInt, Field(ge=120, le=230)]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    day: date
    message: str = Field(min_length=1, max_length=500)


COMPANIONS = ["pip", "bao", "luna", "kiko", "rumi", "dodo"]
WEB_DIR = Path(__file__).resolve().parents[1] / "web"
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
    "form-action 'self'; object-src 'none'"
)


class AvatarRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    companion: Literal["pip", "bao", "luna", "kiko", "rumi", "dodo"]


def recipe_slug(name: str) -> str:
    """Turn a dish name into a lowercase, hyphenated slug."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


app = FastAPI()
logger = logging.getLogger("fitnessai")


@app.middleware("http")
async def web_security_headers(request, call_next):
    """Apply a strict content policy to the web pages only."""
    response = await call_next(request)
    if request.url.path.startswith("/web"):
        response.headers["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response


def get_conn() -> Generator:
    """Yield a database connection and close it afterwards."""
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


def get_today() -> date:
    """Return today's date."""
    return date.today()


def get_current_user_id(
    token: str = Depends(OAuth2PasswordBearer(tokenUrl="/auth/login")),
    conn=Depends(get_conn),
) -> int:
    """Validate a bearer token and confirm its user still exists."""
    unauthorized = HTTPException(
        status_code=401,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        user_id = decode_access_token(token)
    except ValueError:
        raise unauthorized from None

    row = conn.execute(
        "SELECT 1 FROM users WHERE user_id = %s", (user_id,)
    ).fetchone()
    if row is None:
        raise unauthorized
    return user_id


def _require_owned_session(conn, session_id: int, user_id: int) -> dict:
    """Load a session only when it belongs to the authenticated user."""
    session = get_session(conn, session_id)
    if session is None or session["user_id"] != user_id:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


def _run_session_action(action: Callable):
    """Map session operation errors to safe HTTP responses."""
    try:
        return action()
    except LookupError:
        raise HTTPException(status_code=404, detail="Not found") from None
    except SessionLockedError:
        raise HTTPException(
            status_code=409, detail="Session can no longer be edited"
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc):
    """Return request validation errors without echoing submitted values."""
    return JSONResponse(status_code=422, content={"detail": "Invalid request"})


@app.exception_handler(Exception)
async def unhandled_error_handler(request, exc):
    logger.error(
        "Unhandled %s on %s %s",
        type(exc).__name__,
        request.method,
        request.url.path,
    )
    return JSONResponse(
        status_code=500, content={"detail": "Internal server error"}
    )


@app.get("/health")
def health() -> dict:
    """Report that the API is running."""
    return {"status": "ok"}


@app.post("/auth/signup", status_code=201)
def signup(
    request: SignupRequest,
    conn=Depends(get_conn),
    today: date = Depends(get_today),
) -> dict:
    """Create an account."""
    try:
        user_id = create_user(
            conn,
            request.email,
            request.password,
            request.date_of_birth,
            request.fitness_level,
            request.goal,
            request.diet_type,
            today=today,
        )
    except EmailTakenError:
        raise HTTPException(status_code=409, detail="Email already registered") from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"user_id": user_id}


@app.post("/auth/login")
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    conn=Depends(get_conn),
) -> dict:
    """Authenticate and return a bearer token."""
    user_id = authenticate(conn, form.username, form.password)
    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {
        "access_token": create_access_token(user_id),
        "token_type": "bearer",
    }


@app.get("/me")
def me(
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Return the authenticated user's profile."""
    row = conn.execute(
        """
        SELECT fitness_level, goal, diet_type
        FROM users
        WHERE user_id = %s
        """,
        (user_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=401,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return {
        "user_id": user_id,
        "fitness_level": row[0],
        "goal": row[1],
        "diet_type": row[2],
    }


@app.get("/me/settings")
def read_settings(
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Return the authenticated user's reminder settings."""
    row = conn.execute(
        """
        SELECT missed_threshold_days, reminders_enabled
        FROM users
        WHERE user_id = %s
        """,
        (user_id,),
    ).fetchone()
    return {
        "missed_threshold_days": row[0],
        "reminders_enabled": bool(row[1]),
    }


@app.put("/me/settings")
def update_settings(
    request: SettingsRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Update the authenticated user's reminder settings."""
    try:
        conn.execute(
            """
            UPDATE users
            SET missed_threshold_days = %s, reminders_enabled = %s
            WHERE user_id = %s
            """,
            (
                request.missed_threshold_days,
                request.reminders_enabled,
                user_id,
            ),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {
        "missed_threshold_days": request.missed_threshold_days,
        "reminders_enabled": request.reminders_enabled,
    }


@app.get("/me/reminders")
def read_reminders(
    unread_only: bool = False,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> list[dict]:
    """Return the authenticated user's reminders."""
    reminders = list_reminders(conn, user_id, unread_only)
    return [
        {
            **reminder,
            "created_at": reminder["created_at"].isoformat(),
            "read_at": (
                reminder["read_at"].isoformat()
                if reminder["read_at"] is not None
                else None
            ),
        }
        for reminder in reminders
    ]


@app.post("/me/reminders/{reminder_id}/read")
def read_reminder(
    reminder_id: int,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Mark one of the authenticated user's reminders as read."""
    if not mark_read(conn, user_id, reminder_id):
        raise HTTPException(status_code=404, detail="Reminder not found")
    return {"read": True}


@app.get("/me/allergies")
def read_allergies(
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Return the authenticated user's allergies and confirmation status."""
    user = conn.execute(
        "SELECT allergies_confirmed FROM users WHERE user_id = %s",
        (user_id,),
    ).fetchone()
    allergens = conn.execute(
        """
        SELECT allergen
        FROM user_allergies
        WHERE user_id = %s
        ORDER BY allergen
        """,
        (user_id,),
    ).fetchall()
    return {
        "allergens": [row[0] for row in allergens],
        "confirmed": bool(user[0]),
    }


@app.put("/me/allergies")
def replace_allergies(
    request: AllergyRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Replace allergies and confirm the user's allergy information."""
    allergens = sorted(set(request.allergens))
    try:
        conn.execute(
            "DELETE FROM user_allergies WHERE user_id = %s",
            (user_id,),
        )
        for allergen in allergens:
            conn.execute(
                """
                INSERT INTO user_allergies (user_id, allergen)
                VALUES (%s, %s)
                """,
                (user_id, allergen),
            )
        conn.execute(
            "UPDATE users SET allergies_confirmed = TRUE WHERE user_id = %s",
            (user_id,),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"allergens": allergens, "confirmed": True}


@app.get("/me/equipment")
def read_equipment(
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Return the authenticated user's equipment."""
    rows = conn.execute(
        """
        SELECT equipment
        FROM user_equipments
        WHERE user_id = %s
        ORDER BY equipment
        """,
        (user_id,),
    ).fetchall()
    return {"equipment": [row[0] for row in rows]}


@app.put("/me/equipment")
def replace_equipment(
    request: EquipmentRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Replace the authenticated user's equipment."""
    equipment = sorted(set(request.equipment))
    try:
        conn.execute(
            "DELETE FROM user_equipments WHERE user_id = %s",
            (user_id,),
        )
        for item in equipment:
            conn.execute(
                """
                INSERT INTO user_equipments (user_id, equipment)
                VALUES (%s, %s)
                """,
                (user_id, item),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"equipment": equipment}


@app.get("/recipes/safe")
def read_safe_recipes(
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> list[dict]:
    """Return recipes that match the user's diet and allergies."""
    if not allergies_confirmed(conn, user_id):
        raise HTTPException(
            status_code=409,
            detail="Please confirm your allergies before viewing recipes",
        )
    ids = [recipe_id for recipe_id, _ in safe_recipes(conn, user_id)]
    rows = conn.execute(
        """
        SELECT recipe_id, dish_name, diet_type, cost
        FROM recipes
        WHERE recipe_id = ANY(%s::int[])
        ORDER BY dish_name
        """,
        (ids,),
    ).fetchall()
    return [
        {
            "recipe_id": row[0],
            "dish_name": row[1],
            "diet_type": row[2],
            "cost": row[3],
            "slug": recipe_slug(row[1]),
        }
        for row in rows
    ]


@app.get("/recipes/{recipe_id}")
def read_recipe(
    recipe_id: int,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Return one recipe, only if it is safe for the user."""
    if not allergies_confirmed(conn, user_id):
        raise HTTPException(
            status_code=409,
            detail="Please confirm your allergies before viewing recipes",
        )
    if recipe_id not in {safe_id for safe_id, _ in safe_recipes(conn, user_id)}:
        raise HTTPException(status_code=404, detail="Recipe not found")
    row = conn.execute(
        """
        SELECT dish_name, diet_type, cost, steps
        FROM recipes
        WHERE recipe_id = %s
        """,
        (recipe_id,),
    ).fetchone()
    allergens = conn.execute(
        """
        SELECT allergen
        FROM recipe_allergens
        WHERE recipe_id = %s
        ORDER BY allergen
        """,
        (recipe_id,),
    ).fetchall()
    return {
        "recipe_id": recipe_id,
        "dish_name": row[0],
        "diet_type": row[1],
        "cost": row[2],
        "steps": row[3],
        "slug": recipe_slug(row[0]),
        "allergens": [item[0] for item in allergens],
    }


@app.get("/avatars/options")
def avatar_options() -> dict:
    """List the companions a user can choose."""
    return {"companion": COMPANIONS}


@app.get("/me/avatar")
def read_avatar(
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Return the user's companion, or the default one."""
    row = conn.execute(
        """
        SELECT a.avatar_name
        FROM users u
        LEFT JOIN avatars a ON a.avatar_id = u.avatar_id
        WHERE u.user_id = %s
        """,
        (user_id,),
    ).fetchone()
    return {"companion": row[0] if row[0] in COMPANIONS else "pip"}


@app.put("/me/avatar")
def update_avatar(
    request: AvatarRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Store the user's companion."""
    try:
        conn.execute(
            """
            INSERT INTO avatars (avatar_name) VALUES (%s)
            ON CONFLICT (avatar_name) DO NOTHING
            """,
            (request.companion,),
        )
        conn.execute(
            """
            UPDATE users
            SET avatar_id = (
                SELECT avatar_id FROM avatars WHERE avatar_name = %s
            )
            WHERE user_id = %s
            """,
            (request.companion, user_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"companion": request.companion}


@app.post("/plans/preview")
def preview_plan(
    request: PlanRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Build a session preview without saving it."""
    try:
        if request.area == "full_body":
            return build_full_body_session(
                conn, user_id, request.minutes_available
            )
        return build_session(
            conn, user_id, request.area, request.minutes_available
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@app.post("/sessions", status_code=201)
def create_saved_session(
    request: SaveRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Save a planned session."""
    session = {
        "exercises": [
            item.model_dump() for item in request.exercises
        ],
        "message": None,
    }
    try:
        session_id = save_session(
            conn, user_id, request.planned_date, session
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"session_id": session_id}


@app.get("/sessions")
def read_sessions(
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> list[dict]:
    """List the user's most recent sessions."""
    rows = conn.execute(
        """
        SELECT session_id, planned_date, status, duration
        FROM workout_sessions
        WHERE user_id = %s
        ORDER BY planned_date DESC, session_id DESC
        LIMIT 30
        """,
        (user_id,),
    ).fetchall()
    return [
        {
            "session_id": row[0],
            "planned_date": row[1].isoformat(),
            "status": row[2],
            "duration": row[3],
        }
        for row in rows
    ]


@app.get("/sessions/{session_id}")
def read_session(
    session_id: int,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
):
    """Return a session owned by the authenticated user."""
    return _require_owned_session(conn, session_id, user_id)


@app.get("/sessions/{session_id}/next-action")
def read_session_next_action(
    session_id: int,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
    today: date = Depends(get_today),
) -> dict:
    """Return the recommended next action for an owned session."""
    session = _require_owned_session(conn, session_id, user_id)
    completed_row = conn.execute(
        "SELECT completed_at FROM workout_sessions WHERE session_id = %s",
        (session_id,),
    ).fetchone()
    threshold_row = conn.execute(
        "SELECT missed_threshold_days FROM users WHERE user_id = %s",
        (user_id,),
    ).fetchone()
    action = next_action(
        session["status"],
        completed_row[0],
        session["planned_date"],
        today,
        threshold_row[0],
    )
    return {
        "action": action,
        "days_late": max(0, (today - session["planned_date"]).days),
    }


@app.put("/sessions/{session_id}")
def edit_session(
    session_id: int,
    request: UpdateRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Replace a session's exercises."""
    _require_owned_session(conn, session_id, user_id)
    exercises = [item.model_dump() for item in request.exercises]
    version = _run_session_action(
        lambda: update_session(conn, session_id, exercises)
    )
    return {"version": version}


@app.post("/sessions/{session_id}/exercises/{exercise_id}/feedback")
def submit_exercise_feedback(
    session_id: int,
    exercise_id: int,
    request: FeedbackRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Record the outcome of an exercise in an owned session."""
    _run_session_action(
        lambda: record_feedback(
            conn, session_id, user_id, exercise_id, request.outcome
        )
    )
    return {"outcome": request.outcome}


@app.get("/sessions/{session_id}/versions")
def read_session_versions(
    session_id: int,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
):
    """List versions of a session owned by the authenticated user."""
    _require_owned_session(conn, session_id, user_id)
    return _run_session_action(lambda: list_versions(conn, session_id))


@app.post("/sessions/{session_id}/revert/{version}")
def restore_session_version(
    session_id: int,
    version: int,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> dict:
    """Restore a prior session version."""
    _require_owned_session(conn, session_id, user_id)
    new_version = _run_session_action(
        lambda: revert_session(conn, session_id, version)
    )
    return {"version": new_version}


@app.post("/sessions/{session_id}/complete")
def mark_session_completed(
    session_id: int,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
    today: date = Depends(get_today),
) -> dict:
    """Mark a session completed."""
    newly_completed = _run_session_action(
        lambda: complete_session(conn, session_id, user_id, today)
    )
    return {
        "status": "completed",
        "newly_completed": newly_completed,
    }


def _local_day(day: date | None, today: date) -> date:
    """Accept the user's own date, which may be a day either side of the server's."""
    if day is None:
        return today
    if abs((day - today).days) > 1:
        raise HTTPException(status_code=422, detail="Date must be today")
    return day


@app.get("/me/food")
def read_food(
    day: date | None = None,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
    today: date = Depends(get_today),
) -> dict:
    return food_day(conn, user_id, _local_day(day, today))


@app.post("/me/food", status_code=201)
def create_food(
    request: FoodRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
    today: date = Depends(get_today),
) -> dict:
    item = request.item.strip()
    if not item:
        raise HTTPException(status_code=422, detail="Invalid request")
    day = _local_day(request.day, today)
    return {"food_log_id": add_food(conn, user_id, day, item, request.calories)}


@app.delete("/me/food/{food_log_id}", status_code=204)
def remove_food(
    food_log_id: int,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> None:
    if not delete_food(conn, user_id, food_log_id):
        raise HTTPException(status_code=404, detail="Not found")


@app.get("/me/body")
def read_body(
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
) -> list[dict]:
    return body_history(conn, user_id)


@app.put("/me/body")
def write_body(
    request: BodyRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
    today: date = Depends(get_today),
) -> dict:
    day = _local_day(request.day, today)
    save_body(conn, user_id, day, request.weight_kg, request.height_cm)
    return body_history(conn, user_id, 1)[0]


def _chat_context(conn, user_id: int, day: date) -> dict:
    history = body_history(conn, user_id, 1)
    safe = safe_exercises(conn, user_id)
    rows = conn.execute(
        "SELECT exercise_id, area FROM exercise_areas WHERE exercise_id = ANY(%s)",
        ([exercise_id for exercise_id, _ in safe],),
    ).fetchall()
    areas: dict[int, list[str]] = {}
    for exercise_id, area in rows:
        areas.setdefault(exercise_id, []).append(area)
    return {
        "body": history[0] if history else None,
        "food_total": food_day(conn, user_id, day)["total"],
        "streak": streak(conn, user_id, day),
        "exercises": [(name, areas.get(exercise_id, [])) for exercise_id, name in sorted(safe)],
    }


@app.get("/chat")
def chat_start(
    day: date | None = None,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
    today: date = Depends(get_today),
) -> dict:
    return {"messages": nudges(_chat_context(conn, user_id, _local_day(day, today)))}


@app.post("/chat")
def chat_send(
    request: ChatRequest,
    conn=Depends(get_conn),
    user_id: int = Depends(get_current_user_id),
    today: date = Depends(get_today),
) -> dict:
    context = _chat_context(conn, user_id, _local_day(request.day, today))
    return {"reply": reply(request.message, context)}


@app.get("/", include_in_schema=False)
def web_home() -> RedirectResponse:
    """Send visitors to the web app."""
    return RedirectResponse("/web/")


app.mount("/web", StaticFiles(directory=WEB_DIR, html=True), name="web")
