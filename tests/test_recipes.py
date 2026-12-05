from app.recipes import safe_recipes


def test_user_1_gets_safe_recipes(conn):
    result = safe_recipes(conn, 1)
    names = sorted(name for _id, name in result)
    assert names == ["Aloo paratha", "Chana masala", "Idli", "Palak paneer",
                 "Paneer bhurji", "Poha", "Rajma chawal", "Shahi paneer",
                 "Til aloo", "Vegetable upma"]

def test_user_2_gets_safe_recipes(conn):
    result = safe_recipes(conn, 2)
    names = sorted(name for _id, name in result)
    assert names == ["Aloo paratha", "Chana masala", "Idli", "Peanut chutney",
                 "Peanut chutney sandwich", "Peanut rice", "Poha",
                 "Rajma chawal", "Til aloo", "Vegetable upma"]

def test_unknown_user_gets_no_recipes(conn):
    assert safe_recipes(conn, 999) == []

