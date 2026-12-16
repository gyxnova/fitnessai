from pathlib import Path


def rebuild(conn):
    if not (conn.info.dbname or "").endswith("_ml"):
        raise RuntimeError("Refusing to rebuild a database not suffixed with '_ml'")

    conn.execute("DROP SCHEMA public CASCADE")
    conn.execute("CREATE SCHEMA public")

    sql_dir = Path(__file__).resolve().parent.parent / "sql"
    for sql_file in sorted(sql_dir.glob("[0-9][0-9]_*.sql"), key=lambda path: path.name):
        conn.execute(sql_file.read_text(encoding="utf-8"))

    conn.commit()


if __name__ == "__main__":
    import app.db

    connection = app.db.get_connection("fitnessai_ml")
    try:
        rebuild(connection)
    finally:
        connection.close()
