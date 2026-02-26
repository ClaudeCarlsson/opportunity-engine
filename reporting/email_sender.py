"""Optional email delivery for reports."""

import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from pathlib import Path

import aiosmtplib
import asyncio

import config

logger = logging.getLogger(__name__)


class EmailSender:
    """Send reports via email using SMTP."""

    def __init__(self):
        self.host = config.SMTP_HOST
        self.port = config.SMTP_PORT
        self.user = config.SMTP_USER
        self.password = config.SMTP_PASSWORD
        self.to = config.EMAIL_TO

    def is_configured(self) -> bool:
        return bool(self.user and self.password and self.to)

    def send_report(self, report_path: Path, subject: str | None = None):
        """Send a markdown report as an email."""
        if not self.is_configured():
            logger.warning("Email not configured — skipping send")
            return False

        if subject is None:
            subject = f"Opportunity Report — {report_path.stem}"

        content = report_path.read_text()

        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = self.user
        msg["To"] = self.to

        # Plain text version
        msg.attach(MIMEText(content, "plain"))

        try:
            asyncio.run(self._send_async(msg))
            logger.info(f"Report emailed to {self.to}")
            return True
        except Exception as e:
            logger.error(f"Failed to send email: {e}")
            return False

    async def _send_async(self, msg: MIMEMultipart):
        await aiosmtplib.send(
            msg,
            hostname=self.host,
            port=self.port,
            username=self.user,
            password=self.password,
            start_tls=True,
        )
