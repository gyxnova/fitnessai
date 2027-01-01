import datetime

from app.db import get_connection
from app.emailer import send_reminders, smtp_settings
from app.reminders import generate_reminders


if __name__ == "__main__":
    conn = get_connection()
    try:
        # Database time, so the cut-off matches reminders.created_at.
        started = conn.execute("SELECT clock_timestamp()").fetchone()[0]
        conn.commit()
        created = generate_reminders(conn, datetime.date.today())
        print(f"reminders created: {created}")
        settings = smtp_settings()
        if settings is None:
            print("email not configured, nothing sent")
        else:
            sent, failed = send_reminders(conn, started, settings)
            # Counts only: never log addresses.
            print(f"emails sent: {sent}, failed: {failed}")
    finally:
        conn.close()
