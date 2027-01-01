"""Send workout reminder emails over SMTP. Does nothing until SMTP is configured."""
import os
import smtplib
from email.message import EmailMessage

from app.reminders import REMINDER_MESSAGES


def smtp_settings() -> dict | None:
    names = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD")
    if not all(os.getenv(name) for name in names):
        return None
    return {
        "host": os.environ["SMTP_HOST"],
        "port": int(os.getenv("SMTP_PORT") or 587),
        "user": os.environ["SMTP_USER"],
        "password": os.environ["SMTP_PASSWORD"],
        "sender": os.getenv("SMTP_FROM") or os.environ["SMTP_USER"],
    }


def new_reminders(conn, since) -> list[tuple[str, str]]:
    """(email, action) for the newest unread reminder per user created since `since`."""
    return conn.execute(
        """
        SELECT DISTINCT ON (c.user_id) c.email, r.action
        FROM reminders r
        JOIN workout_sessions ws ON ws.session_id = r.session_id
        JOIN users u ON u.user_id = ws.user_id
        JOIN user_credentials c ON c.user_id = u.user_id
        WHERE r.created_at >= %s AND r.read_at IS NULL AND u.reminders_enabled
        ORDER BY c.user_id, ws.planned_date DESC, r.reminder_id DESC
        """,
        (since,),
    ).fetchall()


def send_reminders(conn, since, settings: dict) -> tuple[int, int]:
    """Email each user at most once. Returns (sent, failed)."""
    rows = new_reminders(conn, since)
    if not rows:
        return 0, 0
    sent = failed = 0
    with smtplib.SMTP(settings["host"], settings["port"], timeout=30) as server:
        server.starttls()
        server.login(settings["user"], settings["password"])
        for address, action in rows:
            message = EmailMessage()
            message["Subject"] = "A gentle reminder from FitnessAI"
            message["From"] = settings["sender"]
            message["To"] = address
            message.set_content(
                REMINDER_MESSAGES[action]
                + "\n\nTo stop these emails, turn off reminders in your FitnessAI profile."
            )
            try:
                server.send_message(message)
                sent += 1
            except smtplib.SMTPException:
                failed += 1
    return sent, failed
