"""
Email Service for sending transactional emails
Handles 2FA recovery codes and security notifications

Mail goes out through Resend's HTTP API when RESEND_API_KEY is set. Without a
key the message is skipped and a line is logged, so development works without
an email account. Codes and message bodies are never logged.
"""
import html
import logging
import os
from typing import Optional

import httpx

logger = logging.getLogger(__name__)

RESEND_API_URL = "https://api.resend.com/emails"
SEND_TIMEOUT_SECONDS = 10.0


def _mask_email(address: str) -> str:
    """j***@example.com: enough to tell messages apart in logs."""
    local, _, domain = address.partition("@")
    if not domain:
        return "***"
    return f"{local[:1]}***@{domain}"


class EmailService:
    """Service for sending transactional emails"""

    def __init__(self):
        self.resend_api_key = os.getenv("RESEND_API_KEY", "").strip()
        self.from_email = os.getenv("FROM_EMAIL", "noreply@mkchain.com")
        self.from_name = os.getenv("FROM_NAME", "MKChain Security")

    @property
    def is_configured(self) -> bool:
        """True when a real provider key is set (not the .env.example placeholder)."""
        return bool(self.resend_api_key) and not self.resend_api_key.startswith("re_your_")

    async def send_2fa_recovery_code(
        self,
        to_email: str,
        recovery_code: str,
        expires_in_minutes: int = 10
    ) -> bool:
        """
        Send 2FA recovery code via email

        Args:
            to_email: Recipient email address
            recovery_code: 6-digit recovery code
            expires_in_minutes: Code expiry time in minutes

        Returns:
            True if email sent successfully, False otherwise
        """
        subject = "Your MKChain 2FA recovery code"

        body = f"""Hello,

Someone signed in to your MKChain account with your password and asked to turn off two-factor authentication because the authenticator is lost.

Your recovery code is: {recovery_code}

It expires in {expires_in_minutes} minutes and works once. Entering it turns off two-factor authentication on your account.

If this was not you, do not share the code. Change your password now: someone else knows it.

MKChain Security
"""

        code = html.escape(recovery_code)
        html_body = f"""<!DOCTYPE html>
<html>
<body style="font-family: Arial, sans-serif; line-height: 1.6; color: #1f2328;">
  <div style="max-width: 560px; margin: 0 auto; padding: 24px;">
    <h2 style="font-weight: 500;">Your 2FA recovery code</h2>
    <p>Someone signed in to your MKChain account with your password and asked to turn off two-factor authentication because the authenticator is lost.</p>
    <p style="font-family: monospace; font-size: 28px; letter-spacing: 4px; padding: 16px; background: #f4f4f5; border-radius: 8px; text-align: center;">{code}</p>
    <p>It expires in {int(expires_in_minutes)} minutes and works once. Entering it turns off two-factor authentication on your account.</p>
    <p><strong>If this was not you</strong>, do not share the code. Change your password now: someone else knows it.</p>
    <p style="margin-top: 32px; font-size: 12px; color: #6b7280;">MKChain Security. This is an automated email.</p>
  </div>
</body>
</html>
"""

        return await self._send_email(to_email, subject, body, html_body)

    async def send_2fa_recovery_notification(
        self,
        to_email: str,
        ip_address: str,
        timestamp: str
    ) -> bool:
        """
        Send notification after successful 2FA recovery

        Args:
            to_email: Recipient email address
            ip_address: IP address where recovery was performed
            timestamp: When recovery was completed

        Returns:
            True if email sent successfully, False otherwise
        """
        subject = "Two-factor authentication was turned off on your MKChain account"

        body = f"""Hello,

Two-factor authentication on your MKChain account was turned off with an email recovery code.

Time: {timestamp}
IP address: {ip_address}

Set up two-factor authentication again in Security settings.

If this was not you, change your password and review your account activity now.

MKChain Security
"""

        html_body = f"""<!DOCTYPE html>
<html>
<body style="font-family: Arial, sans-serif; line-height: 1.6; color: #1f2328;">
  <div style="max-width: 560px; margin: 0 auto; padding: 24px;">
    <h2 style="font-weight: 500;">Two-factor authentication was turned off</h2>
    <p>Two-factor authentication on your MKChain account was turned off with an email recovery code.</p>
    <ul>
      <li>Time: {html.escape(timestamp)}</li>
      <li>IP address: {html.escape(ip_address)}</li>
    </ul>
    <p>Set up two-factor authentication again in Security settings.</p>
    <p><strong>If this was not you</strong>, change your password and review your account activity now.</p>
    <p style="margin-top: 32px; font-size: 12px; color: #6b7280;">MKChain Security. This is an automated email.</p>
  </div>
</body>
</html>
"""

        return await self._send_email(to_email, subject, body, html_body)

    async def _send_email(
        self,
        to_email: str,
        subject: str,
        body: str,
        html_body: Optional[str] = None
    ) -> bool:
        """
        Send one email through Resend.

        Returns False when no provider is configured or the send fails; the
        caller decides what that means. Never logs the body, which can hold
        a one-time code.
        """
        recipient = _mask_email(to_email)

        if not self.is_configured:
            logger.warning(
                "Email not sent (RESEND_API_KEY is not set): to=%s subject=%r",
                recipient, subject,
            )
            return False

        payload = {
            "from": f"{self.from_name} <{self.from_email}>",
            "to": [to_email],
            "subject": subject,
            "text": body,
        }
        if html_body:
            payload["html"] = html_body

        try:
            async with httpx.AsyncClient(timeout=SEND_TIMEOUT_SECONDS) as client:
                response = await client.post(
                    RESEND_API_URL,
                    json=payload,
                    headers={"Authorization": f"Bearer {self.resend_api_key}"},
                )
        except httpx.HTTPError as e:
            logger.error("Email send failed: to=%s error=%s", recipient, type(e).__name__)
            return False

        if response.status_code >= 300:
            logger.error(
                "Email provider rejected message: to=%s status=%s",
                recipient, response.status_code,
            )
            return False

        logger.info("Email sent: to=%s subject=%r", recipient, subject)
        return True
