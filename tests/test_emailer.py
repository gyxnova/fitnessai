from app import emailer


SETTINGS = {"host": "h", "port": 587, "user": "u", "password": "p", "sender": "s@example.com"}


class FakeSMTP:
    sent = []

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def starttls(self):
        pass

    def login(self, user, password):
        pass

    def send_message(self, message):
        FakeSMTP.sent.append(message)


def test_not_configured_without_all_settings(monkeypatch):
    for name in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.delenv(name, raising=False)
    assert emailer.smtp_settings() is None


def test_sends_one_message_per_row(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(emailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(emailer, "new_reminders", lambda conn, since: [("a@example.com", "remind")])

    assert emailer.send_reminders(None, None, SETTINGS) == (1, 0)
    assert FakeSMTP.sent[0]["To"] == "a@example.com"


def test_no_connection_when_nothing_to_send(monkeypatch):
    monkeypatch.setattr(emailer, "new_reminders", lambda conn, since: [])
    monkeypatch.setattr(emailer.smtplib, "SMTP", None)

    assert emailer.send_reminders(None, None, SETTINGS) == (0, 0)
