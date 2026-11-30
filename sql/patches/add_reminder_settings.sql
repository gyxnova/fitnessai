ALTER TABLE users
    ADD COLUMN missed_threshold_days INTEGER NOT NULL DEFAULT 2
        CHECK (missed_threshold_days BETWEEN 1 AND 14),
    ADD COLUMN reminders_enabled BOOLEAN NOT NULL DEFAULT TRUE;