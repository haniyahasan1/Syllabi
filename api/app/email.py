"""Sending sign-in codes: printed to the console in dev, sent with Amazon SES in production."""

import json
import threading
from pathlib import Path
from typing import Protocol

from mypy_boto3_ses import SESClient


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
        self._client.send_email(
            Source=self._sender,
            Destination={"ToAddresses": [email]},
            Message={
                "Subject": {"Data": f"{code} is your Syllabi sign-in code"},
                "Body": {"Text": {"Data": body}},
            },
        )
