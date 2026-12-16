"""A failed sign-in email must never put the address in an error, a traceback or a log line.

SES error messages quote the address ("Email address is not verified ... <address>"), so the
raw botocore error must not escape the sender.
"""

import logging
import traceback

import boto3
import pytest
from botocore.stub import Stubber
from fastapi.testclient import TestClient

from app.deps import get_email_sender
from app.email import EmailDeliveryError, SesEmailSender
from app.main import app

EMAIL = "maya@example.edu"
SENDER = "codes@example.edu"


def _failing_ses_sender() -> SesEmailSender:
    client = boto3.client(
        "ses",
        region_name="us-east-1",
        aws_access_key_id="test",
        aws_secret_access_key="test",  # noqa: S106 (test value)
    )
    stubber = Stubber(client)
    stubber.add_client_error(
        "send_email",
        service_error_code="MessageRejected",
        service_message=f"Email address is not verified: {EMAIL}, {SENDER}",
    )
    stubber.activate()
    return SesEmailSender(client, SENDER)


def test_ses_failure_becomes_an_error_without_the_address() -> None:
    with pytest.raises(EmailDeliveryError) as excinfo:
        _failing_ses_sender().send_login_code(EMAIL, "123456")
    assert str(excinfo.value) == "MessageRejected"
    # No chained botocore error either: a logged traceback would print its message.
    full = "".join(traceback.format_exception(excinfo.value))
    assert EMAIL not in full and SENDER not in full


def test_request_code_answers_503_and_logs_no_address(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app.dependency_overrides[get_email_sender] = _failing_ses_sender
    try:
        with (
            caplog.at_level(logging.DEBUG),
            TestClient(app, base_url="https://testserver", raise_server_exceptions=False) as c,
        ):
            response = c.post("/auth/request-code", json={"email": EMAIL})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"
    assert EMAIL not in response.text
    assert EMAIL not in caplog.text and SENDER not in caplog.text
