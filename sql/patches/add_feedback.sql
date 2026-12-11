CREATE TABLE exercise_feedback (
    session_id   INTEGER NOT NULL REFERENCES workout_sessions (session_id) ON DELETE CASCADE,
    exercise_id  INTEGER NOT NULL REFERENCES exercises (exercise_id),
    outcome      TEXT NOT NULL CHECK (outcome IN ('completed', 'skipped')),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (session_id, exercise_id)
);
