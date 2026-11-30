import datetime

from app.db import get_connection
from app.reminders import generate_reminders


if __name__ == "__main__":
    conn = get_connection()
    try:
        created = generate_reminders(conn, datetime.date.today())
        print(f"reminders created: {created}")
    finally:
        conn.close()
