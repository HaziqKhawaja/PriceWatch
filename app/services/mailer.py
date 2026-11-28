"""Send mail over SMTP with the standard library (SPEC 18.6)."""

import smtplib
import ssl
from email import policy
from email.message import EmailMessage

from app.config import get_settings

SUBJECT_LIMIT = 200
# Fold only at RFC 5322's hard limit: the default 78 makes Python RFC 2047-encode the long
# List-Unsubscribe URL, which mail clients then don't recognise.
_POLICY = policy.SMTP.clone(max_line_length=998)


class MailError(Exception):
    """Email could not be sent (not configured, or the SMTP exchange failed)."""


def _clean_subject(subject: str) -> str:
    return subject.replace("\r", "").replace("\n", "")[:SUBJECT_LIMIT]


def send_email(
    to: str,
    subject: str,
    text: str,
    html: str,
    headers: dict[str, str] | None = None,
) -> None:
    settings = get_settings()
    if not settings.email_enabled:
        raise MailError("Email is not configured")
    message = EmailMessage(policy=_POLICY)
    message["From"] = settings.SMTP_FROM
    message["To"] = to
    message["Subject"] = _clean_subject(subject)
    for name, value in (headers or {}).items():
        message[name] = value
    message.set_content(text)
    message.add_alternative(html, subtype="html")

    host, port, timeout = settings.SMTP_HOST, settings.SMTP_PORT, settings.SMTP_TIMEOUT_SECONDS
    try:
        if settings.SMTP_SECURITY == "ssl":
            client = smtplib.SMTP_SSL(
                host, port, timeout=timeout, context=ssl.create_default_context()
            )
        else:
            client = smtplib.SMTP(host, port, timeout=timeout)
        with client:
            if settings.SMTP_SECURITY == "starttls":
                client.starttls(context=ssl.create_default_context())
            if settings.SMTP_USERNAME:
                client.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            client.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        # Never include credentials; the exception text from smtplib does not.
        raise MailError(f"{type(exc).__name__}: {exc}") from None
