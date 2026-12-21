"""E-mail transport. `smtp` talks to a real server (Mailpit in dev); `mock` keeps messages in memory (tests)."""

from __future__ import annotations

import smtplib
import ssl
from abc import abstractmethod
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from core.common.adapters import Adapter, registry


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    security: str  # NONE, TLS (STARTTLS) or SSL
    username: str
    password: str
    from_email: str
    from_name: str = ""
    reply_to: str = ""
    admin_bcc: str = ""
    timeout: int = 10

    def __repr__(self) -> str:  # never let the password reach a log or a traceback
        return f"SmtpConfig({self.host}:{self.port}, {self.security})"


@dataclass(frozen=True)
class OutgoingEmail:
    to: str
    subject: str
    text: str
    html: str
    bcc: str = ""
    attachments: tuple[tuple[str, str, bytes], ...] = ()  # (file name, content type, content)


class EmailDeliveryError(Exception):
    """The message could not be handed over. `reason` is a short code that is safe to show to an administrator."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class EmailAdapter(Adapter):
    @abstractmethod
    def send(self, config: SmtpConfig, message: OutgoingEmail) -> str:
        """Send one message and return its Message-ID. Raises `EmailDeliveryError`."""


def build(config: SmtpConfig, message: OutgoingEmail) -> EmailMessage:
    mail = EmailMessage()
    mail["Subject"] = message.subject
    mail["From"] = formataddr((config.from_name, config.from_email)) if config.from_name else config.from_email
    mail["To"] = message.to
    if config.reply_to:
        mail["Reply-To"] = config.reply_to
    mail["Message-ID"] = make_msgid()
    mail.set_content(message.text)
    mail.add_alternative(message.html, subtype="html")
    for name, content_type, content in message.attachments:
        maintype, _, subtype = content_type.split(";")[0].partition("/")
        mail.add_attachment(content, maintype=maintype, subtype=subtype, filename=name)
    return mail


def envelope_from(config: SmtpConfig) -> str:
    from email.utils import parseaddr

    return parseaddr(config.from_email)[1] or config.from_email


class SmtpEmailAdapter(EmailAdapter):
    def send(self, config: SmtpConfig, message: OutgoingEmail) -> str:
        mail = build(config, message)
        recipients = [message.to, *([message.bcc] if message.bcc else [])]  # Bcc is envelope only, never a header
        context = ssl.create_default_context()
        try:
            client: smtplib.SMTP
            if config.security == "SSL":
                client = smtplib.SMTP_SSL(config.host, config.port, timeout=config.timeout, context=context)
            else:
                client = smtplib.SMTP(config.host, config.port, timeout=config.timeout)
            with client:
                if config.security == "TLS":
                    client.starttls(context=context)
                if config.username:
                    client.login(config.username, config.password)
                client.send_message(mail, from_addr=envelope_from(config), to_addrs=recipients)
        except smtplib.SMTPAuthenticationError:
            raise EmailDeliveryError("authentication_failed") from None
        except smtplib.SMTPRecipientsRefused:
            raise EmailDeliveryError("recipient_refused") from None
        except smtplib.SMTPSenderRefused:
            raise EmailDeliveryError("sender_refused") from None
        except ssl.SSLError:
            raise EmailDeliveryError("tls_failed") from None
        except TimeoutError:
            raise EmailDeliveryError("timeout") from None
        except smtplib.SMTPException:
            raise EmailDeliveryError("smtp_error") from None
        except OSError:
            raise EmailDeliveryError("connection_failed") from None
        return str(mail["Message-ID"])


@dataclass(frozen=True)
class SentEmail:
    config: SmtpConfig
    message: OutgoingEmail


class MockEmailAdapter(EmailAdapter):
    outbox: list[SentEmail] = []
    failures: list[str] = []  # reasons to fail with, consumed one per send

    def send(self, config: SmtpConfig, message: OutgoingEmail) -> str:
        if MockEmailAdapter.failures:
            raise EmailDeliveryError(MockEmailAdapter.failures.pop(0))
        MockEmailAdapter.outbox.append(SentEmail(config, message))
        return f"<mock-{len(MockEmailAdapter.outbox)}@localhost>"

    @classmethod
    def clear(cls) -> None:
        cls.outbox = []
        cls.failures = []


registry.register("email", "smtp", SmtpEmailAdapter)
registry.register("email", "mock", MockEmailAdapter)
