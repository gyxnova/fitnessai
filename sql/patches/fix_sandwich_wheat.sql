-- The sandwich is made with bread, so it must be hidden from wheat-allergic users.
INSERT INTO recipe_allergens (recipe_id, allergen)
SELECT r.recipe_id, 'wheat'
FROM recipes r
WHERE r.dish_name = 'Peanut chutney sandwich'
  AND NOT EXISTS (
      SELECT 1 FROM recipe_allergens a
      WHERE a.recipe_id = r.recipe_id AND a.allergen = 'wheat'
  );
