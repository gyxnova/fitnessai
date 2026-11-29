UPDATE users
SET allergies_confirmed = TRUE
WHERE EXISTS (
    SELECT 1 FROM user_allergies ua WHERE ua.user_id = users.user_id
);