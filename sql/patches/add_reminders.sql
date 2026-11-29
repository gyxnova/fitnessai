CREATE TABLE reminders (
    reminder_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    session_id   INTEGER NOT NULL REFERENCES workout_sessions (session_id) ON DELETE CASCADE,
    action       TEXT NOT NULL
        CHECK (action IN ('gentle_remind', 'remind', 'shorter_session', 'adjust_plan')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    read_at      TIMESTAMPTZ,
    UNIQUE (session_id, action)
);