"""
email_service.py
------------------
Sends the generated PDF report as an email attachment via SMTP.

Kept deliberately provider-agnostic (plain smtplib rather than a specific
API) since the README only promises "optional email delivery via SMTP" --
this works with Gmail (with an app password), Outlook, or any standard
SMTP server, configured entirely through environment variables.
"""
import os
import smtplib
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
REPORT_EMAIL_USER = os.environ.get("REPORT_EMAIL_USER")
REPORT_EMAIL_PASSWORD = os.environ.get("REPORT_EMAIL_PASSWORD")


class EmailNotConfiguredError(RuntimeError):
    pass


def send_report_email(to_address: str, subject: str, body: str, attachment_path: str):
    if not REPORT_EMAIL_USER or not REPORT_EMAIL_PASSWORD:
        raise EmailNotConfiguredError(
            "REPORT_EMAIL_USER / REPORT_EMAIL_PASSWORD not set in environment."
        )
    if not os.path.exists(attachment_path):
        raise FileNotFoundError(attachment_path)

    msg = MIMEMultipart()
    msg["From"] = REPORT_EMAIL_USER
    msg["To"] = to_address
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain"))

    with open(attachment_path, "rb") as f:
        part = MIMEApplication(f.read(), Name=os.path.basename(attachment_path))
    part["Content-Disposition"] = f'attachment; filename="{os.path.basename(attachment_path)}"'
    msg.attach(part)

    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.starttls()
        server.login(REPORT_EMAIL_USER, REPORT_EMAIL_PASSWORD)
        server.sendmail(REPORT_EMAIL_USER, [to_address], msg.as_string())
