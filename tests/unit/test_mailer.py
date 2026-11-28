import pytest

from app.config import get_settings
from app.services import mailer
from app.services.mailer import MailError


def send(**kwargs):
    mailer.send_email(
        kwargs.pop("to", "u@example.com"),
        kwargs.pop("subject", "Hi"),
        "plain",
        "<p>html</p>",
        **kwargs,
    )


def test_disabled_raises_without_connecting(fake_smtp):
    with pytest.raises(MailError, match="Email is not configured"):
        send()
    assert fake_smtp.log == []


def test_starttls_with_login(email_on, fake_smtp, monkeypatch):
    monkeypatch.setenv("SMTP_USERNAME", "user")
    monkeypatch.setenv("SMTP_PASSWORD", "pw")
    get_settings.cache_clear()
    send(headers={"List-Unsubscribe": "<http://x>"})
    (conn,) = fake_smtp.log
    assert [c[0] for c in conn.calls] == ["connect", "starttls", "login", "send"]
    assert conn.calls[0] == ("connect", "smtp", "smtp.test", 587, 10)
    assert conn.calls[2] == ("login", "user", "pw")
    msg = conn.messages[0]
    assert msg["From"] == "PriceWatch <alerts@app.test>"
    assert msg["To"] == "u@example.com"
    assert msg["List-Unsubscribe"] == "<http://x>"
    assert msg.get_content_type() == "multipart/alternative"
    assert [p.get_content_type() for p in msg.iter_parts()] == ["text/plain", "text/html"]


def test_ssl_mode_skips_starttls_and_login_without_credentials(email_on, fake_smtp, monkeypatch):
    monkeypatch.setenv("SMTP_SECURITY", "ssl")
    get_settings.cache_clear()
    send()
    (conn,) = fake_smtp.log
    assert [c[0] for c in conn.calls] == ["connect", "send"]
    assert conn.calls[0][1] == "ssl"


def test_none_mode_is_plain(email_on, fake_smtp, monkeypatch):
    monkeypatch.setenv("SMTP_SECURITY", "none")
    get_settings.cache_clear()
    send()
    assert [c[0] for c in fake_smtp.log[0].calls] == ["connect", "send"]
    assert fake_smtp.log[0].calls[0][1] == "smtp"


@pytest.mark.parametrize("stage", ["connect", "send"])
def test_smtp_errors_become_mail_error(email_on, fake_smtp, stage):
    fake_smtp.fail_on = stage
    with pytest.raises(MailError):
        send()


def test_login_failure_becomes_mail_error_without_password(email_on, fake_smtp, monkeypatch):
    monkeypatch.setenv("SMTP_USERNAME", "user")
    monkeypatch.setenv("SMTP_PASSWORD", "topsecret")
    get_settings.cache_clear()
    fake_smtp.fail_on = "login"
    with pytest.raises(MailError) as exc:
        send()
    assert "topsecret" not in str(exc.value)


def test_subject_strips_newlines_and_caps_length(email_on, fake_smtp):
    send(subject="Hello\r\nBcc: evil@example.com" + "x" * 300)
    subject = fake_smtp.log[0].messages[0]["Subject"]
    assert "\n" not in subject and "\r" not in subject
    assert subject.startswith("HelloBcc: evil@example.com")
    assert len(subject) == 200


def test_long_list_unsubscribe_header_is_not_encoded(email_on, fake_smtp):
    url = "<http://localhost:5173/api/v1/email/unsubscribe?token=" + "a" * 200 + ">"
    send(subject="Price drop: Ünïcode " + "x" * 150, headers={"List-Unsubscribe": url})
    (conn,) = fake_smtp.log
    raw = conn.messages[0].as_bytes().decode()
    assert f"List-Unsubscribe: {url}\r\n" in raw
    assert "=?utf-8?" in raw  # non-ASCII subject still RFC 2047-encoded
