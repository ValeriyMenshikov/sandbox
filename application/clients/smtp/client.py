import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from application.di import DI
from application.di.types import NotSingletonClient
from application.settings import Settings


class MailClient(NotSingletonClient):
    """Not-singleton: SMTP is not a pooled resource here.

    Every `send_email()` call already opens and closes its own
    `smtplib.SMTP` connection (see `_send_email_mailhog` below) -- there is
    no persistent connection/pool to own, so this stays the "short-lived,
    nothing to pool" shape `NotSingletonClient` is for. `connect()`/
    `disconnect()` are left as the inherited no-ops: there is nothing to do
    at those points without changing `send_email`'s existing per-call
    connection behaviour, which is out of this task's scope.
    """

    def __init__(self) -> None:
        self.settings = Settings()

    async def send_email(self, subject: str, text: str, to: str) -> None:
        msg = self._build_message(subject, text, to)
        self._send_email_mailhog(msg)

    def _build_message(self, subject: str, text: str, to: str) -> MIMEMultipart:
        msg = MIMEMultipart()

        msg["From"] = self.settings.MAIL_FROM
        msg["To"] = to
        msg["Subject"] = subject
        msg.attach(MIMEText(text, "plain"))
        return msg

    def _send_email_mailhog(self, msg: MIMEMultipart) -> None:
        with smtplib.SMTP(self.settings.SMTP_HOST, self.settings.SMTP_PORT) as server:
            server.send_message(msg)


mail_client = DI.resolve(MailClient)
