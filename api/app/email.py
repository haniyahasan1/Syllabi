"""Sending sign-in codes: printed to the console in dev, sent with Amazon SES in production."""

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
