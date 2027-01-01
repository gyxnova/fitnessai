# FitnessAI

![tests](https://github.com/gyxnova/fitnessai/actions/workflows/tests.yml/badge.svg?branch=main)
Live demo: https://fitnessai-bt4k.onrender.com/docs (free hosting: the first request after idle can take about a minute).

A free, budget-friendly fitness and nutrition companion that helps people feel calm and good about their bodies, not stressed about numbers.

This is a portfolio project: I am building it step by step as a real product, and using it to practise ML engineering and MLOps (databases, tests, safe rules first, models later).

> Not medical advice. Version 1 is for adults (18+) only.

## What works today

- **Accounts and login:** signup with an 18+ check, Argon2 password hashing, and 30-minute bearer tokens.
- **Profile:** allergies, equipment, and reminder settings.
- **Safe recipes:** filtered by the user's diet and allergies. The recipes endpoint stays closed (HTTP 409) until the user has confirmed their allergies, including confirming "none".
- **Safe exercises:** filtered by the user's fitness level, goal, and equipment.
- **Plan generator:** the user picks a body area (legs, chest, back, shoulders, arms, core, or full body) and a time. The app builds a session of up to 5 exercises that fits the time. If too few exercises match the user's goal, it adds general exercises and says so clearly.
- **Saved sessions with version history:** update a session, list its versions, and revert to any past version. A revert is saved as a new version, so history is never rewritten. Completed and missed sessions are locked.
- **Completing sessions:** mark a session as done. The date is recorded, the session is locked for edits, and reminders for it stop.
- Per-exercise feedback (completed or skipped), which also sets the exercise's completed flag and locks the session for edits.
- Daily reminder job (02:30 UTC) on GitHub Actions, against the live database.
- An optional personalised ranker, off by default, that reorders the already-safe candidates once a user has 30 feedback answers.
- **Missed-workout logic:** a nudge on the planned day, a reminder after 1 day, a shorter session after the threshold (2 days by default, a per-user setting from 1 to 14), then a suggestion to adjust the plan.
- **In-app reminders:** one reminder per stage per session, never repeated. Users can turn them off. A scheduled job creates them, and no HTTP endpoint can trigger it.
- **276 automated tests.**

### v1 targets

| Target | Status |
|---|---|
| Missed-workout flow covered by unit tests | Done |
| Plans respect goal, equipment, time, and allergies across 50 test profiles | Done: 50 seeded random profiles, 700 plans, 2,822 exercises and 86 recipes checked, 0 violations |
| Exercise recommender beats a random baseline, with reported numbers | Next |

## Safety comes first

Rules decide what is allowed. A model (later) can only rank choices inside what the rules allow.

- A recipe with an allergen the user has is never shown. New users see no recipes until they confirm their allergies.
- An exercise that is too hard, or needs equipment the user does not own, is never shown. The same check runs when a session is saved, updated, or reverted.
- An unknown user gets nothing. The app fails closed.
- The fallback to general exercises only relaxes the goal. It never relaxes level or equipment.
- Every session endpoint takes the user from the login token, never from the request. Another user's session looks exactly like a missing one (identical 404).
- Unexpected errors never reveal internal details, and logs record only the error class.
- The user chooses their goal, area and time freely. The app guides with clear messages instead of blocking, except where safety needs it (allergies must be confirmed before recipes).

## How it works

```
user + chosen area + minutes
        |
        v
safe_exercises (level, goal, equipment rules in SQL)
        |  too few? top up with general-goal exercises, same safety rules
        v
build_session (fit the minutes, up to 5 exercises, clear message)
        |
        v
save_session -> session_versions (every change is a new version)
        |
        v
next_action (per-user threshold) -> reminders (scheduled job)
```
- A 50-profile safety check builds 700 plans and recipe lists for seeded random users, then re-checks every result with its own SQL, independent of the app's filters.

## API

Interactive docs are at `/docs` when the server is running.

| Endpoint | Login needed | What it does |
|---|---|---|
| `GET /health` | No | Health check |
| `POST /auth/signup` | No | Create an account (18+) |
| `POST /auth/login` | No | Get a bearer token |
| `GET /me` | Yes | Profile |
| `GET`, `PUT /me/allergies` | Yes | Allergies (saving confirms them) |
| `GET`, `PUT /me/equipment` | Yes | Equipment |
| `GET`, `PUT /me/settings` | Yes | Missed-workout threshold and reminders on/off |
| `GET /recipes/safe` | Yes | Safe recipes (409 until allergies are confirmed) |
| `POST /plans/preview` | Yes | Build a plan without saving it |
| `POST /sessions` | Yes | Save a plan |
| `GET`, `PUT /sessions/{id}` | Yes | Read or update a session |
| `GET /sessions/{id}/versions` | Yes | Version history |
| `POST /sessions/{id}/revert/{version}` | Yes | Revert to a past version (saved as a new version) |
| `POST /sessions/{id}/complete` | Yes | Mark a session as completed (it is locked afterwards and its reminders stop) |
| `POST /sessions/{id}/exercises/{exercise_id}/feedback` | Yes | Record completed or skipped for one exercise (the session is locked afterwards) |
| `GET /sessions/{id}/next-action` | Yes | What to say about this session today |
| `GET`, `POST`, `DELETE /me/food` | Yes | Daily food log with calories |
| `GET`, `PUT /me/body` | Yes | Height and weight log |
| `GET`, `POST /chat` | Yes | Built-in rule-based helper (no outside AI) |
| `GET /me/reminders` | Yes | In-app reminders |
| `POST /me/reminders/{id}/read` | Yes | Mark a reminder as read |

## Data model

```mermaid
erDiagram
    AVATARS ||--o{ USERS : has
    USERS ||--o| USER_CREDENTIALS : logs_in_with
    USERS ||--o{ USER_ALLERGIES : has
    USERS ||--o{ USER_EQUIPMENTS : owns
    USERS ||--o{ WORKOUT_SESSIONS : plans
    WORKOUT_SESSIONS ||--o{ SESSION_EXERCISES : contains
    WORKOUT_SESSIONS ||--o{ SESSION_VERSIONS : versioned_as
    WORKOUT_SESSIONS ||--o{ REMINDERS : triggers
    WORKOUT_SESSIONS ||--o{ EXERCISE_FEEDBACK : receives
    EXERCISES ||--o{ SESSION_EXERCISES : appears_in
    EXERCISES ||--o{ EXERCISE_FEEDBACK : rated_in
    EXERCISES ||--o{ EXERCISE_GOALS : suits
    EXERCISES ||--o{ EXERCISE_EQUIPMENT : needs
    EXERCISES ||--o{ EXERCISE_AREAS : targets
    RECIPES ||--o{ RECIPE_ALLERGENS : contains
```

The full schema is in `sql/01_schema.sql` (PostgreSQL, 18 tables with CHECK constraints).

## Project layout

```
app/           API and logic (main.py, auth.py, plan_generator.py, sessions.py, reminders.py, ...)
tests/         pytest suite and shared fixtures
sql/           schema and seed files, loaded in file-name order
sql/patches/   one-time patches for databases built from an older schema
ml/            simulators, training and evaluation scripts, and the saved model (ml/models/)
```

## How to run it

Requires Python and PostgreSQL. Commands below are for Windows PowerShell.

1. Clone the repo and create a virtual environment:
   ```
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   py -m pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in the five `DB_` values and `JWT_SECRET` (at least 32 characters). Generate a secret with:
   ```
   py -c "import secrets; print(secrets.token_hex(32))"
   ```
   Never commit `.env`.
3. Create two databases, `fitnessai` and `fitnessai_test`. The tests always use the second one.
   ```
   $env:PGPASSWORD = "your-postgres-password"
   psql -U postgres -c "CREATE DATABASE fitnessai;"
   psql -U postgres -c "CREATE DATABASE fitnessai_test;"
   ```
4. Load the schema and sample data into `fitnessai`:
   ```
   Get-ChildItem sql\[0-9]*.sql | Sort-Object Name | ForEach-Object { psql -U postgres -d fitnessai -f $_.FullName }
   ```
5. Run the tests: `py -m pytest`
6. Start the API: `py -m uvicorn app.main:app --reload`, then open `http://127.0.0.1:8000/docs`.
7. Create reminders (meant to run once a day): `py -m app.run_reminders`

Files in `sql/patches/` are only for a database built from an older schema. A fresh setup does not need them.

## How it is tested

- Tests use a separate database, `fitnessai_test`, so a failing test can never touch real data.
- A pytest fixture wipes that database and rebuilds it from the files in `sql/` before every test.
- The fixture refuses to run if the database name does not end in `_test`.
- Most tests check rules (for example: "every returned exercise needs only equipment the user owns") instead of copying long lists of names, so they keep working as the data grows.
- Safety rules have their own tests: ownership between users, rollback when a save fails halfway, and "never leak internal details".
- GitHub Actions runs the whole suite on every push, using a throwaway PostgreSQL container.

## Machine learning (simulated data)

The machine learning work uses simulated data because there are no real users yet.

- There are no real users yet, so outcomes come from a simulator with planted rules, and the results show the method works, not that real people benefit.
- Baseline version: logistic regression and gradient boosting reach a pooled AUC of 0.618 and 0.619, close to the ceiling of 0.620, against popularity 0.575 and random 0.499, but measured inside a single request (the ordering that matters) the gain over popularity is small, 0.559 versus 0.551, so no model was shipped on that evidence.
- Personalised version: with hidden per-user tastes planted in the simulator (my choice of strength), gradient boosting with per-user feedback-history features reaches a within-request AUC of 0.585 [0.577, 0.592] against popularity 0.554 [0.545, 0.562] and an oracle of 0.600; with tastes switched off, history features give no advantage.
- Cold start: the model beats popularity once a user has about 30 or more feedback answers (30-99 answers: 0.580 vs 0.547; 100+: 0.590 vs 0.556); below that the rule order is used.
- Sensitivity: as the planted effects are scaled up the gap between the models and popularity grows (pooled AUC gap 0.02 at scale 0.5, 0.04 at 1.0, 0.08 at 2.0, 0.10 at 3.0).
- Controls: a shuffled-label test gave an AUC of 0.484, and the features were checked against a list of forbidden columns.
- The ranker only reorders candidates the rules already allow, it is switched by RANKER_ENABLED and RANKER_MIN_HISTORY, and any failure falls back to the rule order.

Run the pipeline with:

```
py -m ml.db_setup
py -m ml.generate_candidates
py -m ml.simulate
py -m ml.train
py -m ml.simulate_v2
py -m ml.train_v2
py -m ml.coldstart
py -m ml.sensitivity
py -m ml.sanity
```

The pipeline needs a separate database named `fitnessai_ml`:

```
psql -U postgres -c "CREATE DATABASE fitnessai_ml;"
```

`ml/data` is not committed.

## Known limitations

- The sample data is small (24 recipes, 70 exercises) and was tagged by me. A fitness professional has not reviewed it.
- Allergen matching is exact text. A recipe with no allergen rows counts as safe, so it relies on complete labelling.
- A completion records the server's date, and there is no way to undo it.
- No rate limiting on login, no password reset, and no email verification.
- Tokens last 30 minutes and there is no logout. Signup reveals whether an email is already registered.
- Ownership is mostly enforced in the API layer. Most functions in sessions.py take no owner, so every new endpoint must call the ownership check. complete_session checks the owner itself.
- Reminder emails are sent only when SMTP secrets (SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD) are set for the daily job. Dates follow the server's time zone, and a day the job misses is never filled in later.
- A short full-body session covers areas in a fixed order, so core is dropped first.
- A revert is rejected if an old version contains an exercise that has since become unsafe for the user.
- Leftover minutes can be lost to rounding when a session is shortened.
- The ranker is validated only on simulated data and is off until a user has 30 feedback answers, so new users always see the rule order.
- Once a session has feedback it can no longer be edited or reverted.
- The deployed image includes pandas and scikit-learn, which makes builds slower on the free tier.

## Roadmap

- Avatar selection
- Real feedback from a small group of users, to compare against the simulated results
- Email reminders, with generic text only
- Later: camera-based pose tracking and a teen profile (separate research)
