"""Local SMTP notification after a successful incident commit."""

from email.message import EmailMessage
from smtplib import SMTP


def notify_dispatch(host, incident):
    message = EmailMessage()
    message["From"] = "api@gotham.example"
    message["To"] = "dispatch@gotham.example"
    message["Subject"] = f"Готэм. Новая заявка {incident['id']}"
    message.set_content(
        f"{incident['title']}\nРайон — {incident['district']}\n"
        f"Уровень — {incident['dangerLevel']}\nСтатус — {incident['status']}\n"
    )
    with SMTP(host, 1025, timeout=3) as client:
        client.send_message(message)
