"""Optional email (SMTP) and SMS (Twilio) delivery."""
import logging
import smtplib
import ssl
from email.message import EmailMessage

import requests
from flask import current_app

log = logging.getLogger(__name__)


def email_enabled() -> bool:
    return bool(current_app.config["SMTP_HOST"])


def sms_enabled() -> bool:
    config = current_app.config
    return bool(config["TWILIO_ACCOUNT_SID"] and config["TWILIO_AUTH_TOKEN"] and config["TWILIO_FROM_NUMBER"])


def send_email(recipient: str, subject: str, body: str) -> str:
    if not email_enabled():
        return "not_configured"
    config = current_app.config
    message = EmailMessage()
    message["From"] = config["SMTP_FROM"] or config["SMTP_USER"]
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(config["SMTP_HOST"], config["SMTP_PORT"], timeout=20) as server:
            server.starttls(context=ssl.create_default_context())
            if config["SMTP_USER"]:
                server.login(config["SMTP_USER"], config["SMTP_PASSWORD"])
            server.send_message(message)
        return "sent"
    except (smtplib.SMTPException, OSError) as exc:
        log.warning("Email delivery failed: %s", exc.__class__.__name__)
        return "failed"


def send_sms(number: str, body: str) -> str:
    if not sms_enabled():
        return "not_configured"
    config = current_app.config
    url = f"https://api.twilio.com/2010-04-01/Accounts/{config['TWILIO_ACCOUNT_SID']}/Messages.json"
    try:
        response = requests.post(url, data={"From": config["TWILIO_FROM_NUMBER"], "To": number,
                                            "Body": body[:600]},
                                 auth=(config["TWILIO_ACCOUNT_SID"], config["TWILIO_AUTH_TOKEN"]), timeout=20)
        response.raise_for_status()
        return "sent"
    except requests.RequestException as exc:
        log.warning("SMS delivery failed: %s", exc.__class__.__name__)
        return "failed"
