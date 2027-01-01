-- Food and body logs. Safe to run more than once.
CREATE TABLE IF NOT EXISTS food_logs (
    food_log_id  INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id      INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    logged_on    DATE NOT NULL,
    item         TEXT NOT NULL CHECK (char_length(item) BETWEEN 1 AND 80),
    calories     INTEGER NOT NULL CHECK (calories BETWEEN 1 AND 3000),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_food_logs_user_date ON food_logs (user_id, logged_on);

CREATE TABLE IF NOT EXISTS body_logs (
    user_id    INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    logged_on  DATE NOT NULL,
    weight_kg  NUMERIC(4,1) NOT NULL CHECK (weight_kg BETWEEN 30 AND 250),
    height_cm  INTEGER NOT NULL CHECK (height_cm BETWEEN 120 AND 230),
    PRIMARY KEY (user_id, logged_on)
);
