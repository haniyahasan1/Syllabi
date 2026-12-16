"""Sending sign-in codes: printed to the console in dev, sent with Amazon SES in production."""

import json
import logging
import threading
from pathlib import Path
from typing import Protocol

from botocore.exceptions import BotoCoreError, ClientError
from mypy_boto3_ses import SESClient

logger = logging.getLogger("syllabi.email")


class EmailDeliveryError(Exception):
    """A sign-in email could not be sent. Carries only an error code, never an address."""


class EmailSender(Protocol):
    def send_login_code(self, email: str, code: str) -> None: ...


def mask_email(email: str) -> str:
    """'maya@example.edu' -> 'm***@example.edu', for the few places an address is displayed."""
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}"


class ConsoleEmailSender:
    """Dev only: prints the code so you can sign in without a real mailbox."""

    def send_login_code(self, email: str, code: str) -> None:
        print(f"[dev email] sign-in code for {mask_email(email)}: {code}", flush=True)


class FileEmailSender:
    """Dev/test only: appends {"to": masked address, "code"} lines to a file.

    The end-to-end browser test reads its sign-in code from here. Refused in production.
    """

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()  # API worker threads may send at the same time

    def send_login_code(self, email: str, code: str) -> None:
        line = json.dumps({"to": mask_email(email), "code": code})
        with self._lock, self._path.open("a", encoding="utf-8") as outbox:
            outbox.write(line + "\n")


class SesEmailSender:
    def __init__(self, client: SESClient, sender: str) -> None:
        self._client = client
        self._sender = sender

    def send_login_code(self, email: str, code: str) -> None:
        body = (
            f"Your Syllabi sign-in code is {code}.\n\n"
            "It expires in 10 minutes. If you didn't ask for it, you can ignore this email."
        )
        try:
            self._client.send_email(
                Source=self._sender,
                Destination={"ToAddresses": [email]},
                Message={
                    "Subject": {"Data": f"{code} is your Syllabi sign-in code"},
                    "Body": {"Text": {"Data": body}},
                },
            )
        except (BotoCoreError, ClientError) as exc:
            # SES messages quote the addresses ("Email address is not verified: ..."), so
            # keep only the error code, and `from None` drops the original from tracebacks.
            error_code = (
                exc.response.get("Error", {}).get("Code", "ClientError")
                if isinstance(exc, ClientError)
                else type(exc).__name__
            )
            logger.warning("sign-in email not sent: %s", error_code)
            raise EmailDeliveryError(error_code) from None
