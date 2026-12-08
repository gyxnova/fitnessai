from app.config import DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD, DB_SSLMODE
import psycopg

def get_connection(dbname=None):
    connection_args = {
        "host": DB_HOST,
        "port": DB_PORT,
        "dbname": dbname or DB_NAME,
        "user": DB_USER,
        "password": DB_PASSWORD,
    }
    if DB_SSLMODE is not None:
        connection_args["sslmode"] = DB_SSLMODE
    return psycopg.connect(**connection_args)


if __name__ == "__main__":

    conn = get_connection()
    print(conn.info.dbname)  # Output: fitnessai
    conn.close()