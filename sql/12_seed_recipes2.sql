INSERT INTO recipes (dish_name, diet_type, cost, steps) VALUES
  ('Aloo paratha', 'veg', 45, 'Mix whole wheat flour with mashed potato and spices, then roll and cook on a hot pan.'),
  ('Peanut chutney', 'veg', 35, 'Roast peanuts and sesame seeds, then grind them with chilies and a little water.'),
  ('Peanut rice', 'veg', 55, 'Stir roasted peanuts into cooked rice with curry leaves and spices.'),
  ('Chana masala', 'veg', 70, 'Simmer chickpeas with onion, tomato, and spices until the gravy thickens.'),
  ('Palak paneer', 'veg', 110, 'Cook paneer cubes in a spiced spinach puree until heated through.'),
  ('Idli', 'veg', 30, 'Steam fermented rice and urad dal batter in idli molds until fluffy.'),
  ('Til aloo', 'veg', 50, 'Pan-cook potato pieces with toasted sesame seeds and spices.'),
  ('Rajma chawal', 'veg', 80, 'Simmer kidney beans with tomato and spices, then serve them with rice.'),
  ('Vegetable upma', 'veg', 40, 'Toast semolina, then cook it with vegetables and seasoned water until soft.'),
  ('Shahi paneer', 'veg', 140, 'Simmer paneer in a creamy cashew gravy seasoned with mild spices.'),
  ('Egg curry', 'non_veg', 75, 'Simmer boiled eggs in an onion and tomato gravy with spices.'),
  ('Egg bhurji', 'non_veg', 55, 'Scramble eggs with onion, tomato, chilies, and spices in a pan.'),
  ('Prawn egg fried rice', 'non_veg', 130, 'Stir-fry prawns and egg with cooked rice, vegetables, and soy sauce.'),
  ('Chicken fried rice', 'non_veg', 120, 'Stir-fry cooked chicken and rice with vegetables and soy sauce.'),
  ('Fish curry', 'non_veg', 150, 'Simmer fish pieces in a spiced tomato and tamarind gravy until cooked.'),
  ('Fish and prawn pulao', 'non_veg', 180, 'Cook rice with fish, prawns, and whole spices until the rice is tender.'),
  ('Chicken korma', 'non_veg', 170, 'Simmer chicken with cashews, yogurt, and spices until tender.'),
  ('Chicken biryani', 'non_veg', 160, 'Layer spiced chicken with rice and cook covered until both are tender.'),
  ('Mutton rogan josh', 'non_veg', 190, 'Slow-cook mutton with onion, tomato, and aromatic spices until tender.'),
  ('Chicken pepper fry', 'non_veg', 145, 'Cook chicken with onion, black pepper, and spices until browned and tender.');

INSERT INTO recipe_allergens (recipe_id, allergen)
SELECT recipes.recipe_id, a.allergen FROM recipes
JOIN (VALUES
  ('Aloo paratha', 'wheat'),
  ('Peanut chutney', 'peanut'),
  ('Peanut chutney', 'sesame'),
  ('Peanut rice', 'peanut'),
  ('Palak paneer', 'milk'),
  ('Til aloo', 'sesame'),
  ('Vegetable upma', 'wheat'),
  ('Shahi paneer', 'tree_nut'),
  ('Shahi paneer', 'milk')
) AS a(name, allergen) ON recipes.dish_name = a.name;

INSERT INTO recipe_allergens (recipe_id, allergen)
SELECT recipes.recipe_id, a.allergen FROM recipes
JOIN (VALUES
  ('Egg curry', 'egg'),
  ('Egg bhurji', 'egg'),
  ('Prawn egg fried rice', 'egg'),
  ('Prawn egg fried rice', 'soy'),
  ('Prawn egg fried rice', 'shellfish'),
  ('Prawn egg fried rice', 'wheat'),
  ('Chicken fried rice', 'soy'),
  ('Chicken fried rice', 'wheat'),
  ('Chicken korma', 'tree_nut'),
  ('Chicken korma', 'milk'),
  ('Chicken biryani', 'milk'),
  ('Mutton rogan josh', 'milk'),
  ('Chicken pepper fry', 'soy')
) AS a(name, allergen) ON recipes.dish_name = a.name;

INSERT INTO recipe_allergens (recipe_id, allergen)
SELECT recipes.recipe_id, a.allergen FROM recipes
JOIN (VALUES
  ('Fish curry', 'fish'),
  ('Fish and prawn pulao', 'fish'),
  ('Fish and prawn pulao', 'shellfish')
) AS a(name, allergen) ON recipes.dish_name = a.name;
