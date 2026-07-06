import smtplib
import re
import logging
from typing import Tuple
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from app.config.settings import settings
from app.database.db_manager import db

logger = logging.getLogger("aurora.email")

class EmailManager:
    """Handles sending secure emails via SMTP (STARTTLS / SSL)."""

    @staticmethod
    def is_valid_email(email: str) -> bool:
        """Regex check for standard email formats."""
        regex = r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$"
        return bool(re.match(regex, email))

    def send_email(self, recipient: str, subject: str, body: str) -> Tuple[bool, str]:
        """Transmits an email to the recipient.
        
        Returns:
            Tuple[bool, str]: (Success status, Result message)
        """
        # 1. Validate inputs
        if not recipient:
            return False, "Recipient email address is missing."
            
        recipient = recipient.strip()
        if not self.is_valid_email(recipient):
            db.add_log("WARNING", "email", f"Invalid recipient email: {recipient}")
            return False, f"'{recipient}' is not a valid email address."
            
        # 2. Check configuration
        smtp_server = settings.SMTP_SERVER
        smtp_port = settings.SMTP_PORT
        sender_email = settings.SMTP_EMAIL
        sender_password = settings.SMTP_PASSWORD

        if not sender_email or not sender_password:
            db.add_log("WARNING", "email", "SMTP credentials are not configured in settings.")
            return False, "Email sender credentials are not configured. Please set them in your settings or .env file."

        db.add_log("INFO", "email", f"Attempting to send email to {recipient} with subject: '{subject}'")

        try:
            # 3. Build email payload
            msg = MIMEMultipart()
            msg["From"] = sender_email
            msg["To"] = recipient
            msg["Subject"] = subject
            
            # Append professional signature
            full_body = f"{body}\n\n---\nSent via Aurora AI Voice Assistant"
            msg.attach(MIMEText(full_body, "plain"))

            # 4. Connect to SMTP Server
            # If port is 465, use SMTP_SSL, else use standard SMTP + STARTTLS
            if smtp_port == 465:
                server = smtplib.SMTP_SSL(smtp_server, smtp_port, timeout=10)
            else:
                server = smtplib.SMTP(smtp_server, smtp_port, timeout=10)
                server.ehlo()
                # Upgrade connection to secure TLS if available
                if server.has_extn("STARTTLS"):
                    server.starttls()
                    server.ehlo()

            # 5. Login and Send
            server.login(sender_email, sender_password)
            server.sendmail(sender_email, recipient, msg.as_string())
            server.quit()
            
            db.add_log("INFO", "email", f"Email successfully sent to {recipient}")
            return True, f"Email sent successfully to {recipient}."

        except smtplib.SMTPAuthenticationError:
            err_msg = "SMTP Authentication failed. Please verify your sender email and password/app password."
            db.add_log("ERROR", "email", err_msg)
            return False, err_msg
        except smtplib.SMTPConnectError:
            err_msg = "Failed to connect to the SMTP server. Please check SMTP host and port settings."
            db.add_log("ERROR", "email", err_msg)
            return False, err_msg
        except Exception as e:
            err_msg = f"Failed to send email due to an error: {e}"
            db.add_log("ERROR", "email", err_msg)
            return False, err_msg

# Global Email Manager Instance
email_manager = EmailManager()
