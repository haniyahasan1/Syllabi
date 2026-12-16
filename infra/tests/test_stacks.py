"""Checks on the synthesized CloudFormation templates: the safety rules hold before deploy.

Synthesis doesn't build the Docker image or touch AWS, so these run offline in seconds.
"""

import json
from pathlib import Path
from typing import Any

import aws_cdk as cdk
import pytest
from aws_cdk.assertions import Match, Template

from syllabi_infra.app_stack import SyllabiStack
from syllabi_infra.github_stack import GithubDeployStack

ENV = cdk.Environment(account="123456789012", region="us-east-1")


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Template:
    web_dist = tmp_path_factory.mktemp("dist")
    (web_dist / "index.html").write_text("<!doctype html><title>Syllabi</title>")
    app = cdk.App()
    stack = SyllabiStack(
        app,
        "Test",
        env=ENV,
        ses_sender="sender@example.com",
        app_secret_name="syllabi/app",  # noqa: S106 (a name, not a value)
        web_dist=str(web_dist),
    )
    return Template.from_stack(stack)


@pytest.fixture(scope="module")
def github_template() -> Template:
    app = cdk.App()
    stack = GithubDeployStack(
        app,
        "GithubTest",
        env=ENV,
        repo="owner/repo",
        # GitHub's immutable form: owner and repo names plus their numeric ids.
        subject_prefix="repo:owner@111/repo@222",
        branch="main",
    )
    return Template.from_stack(stack)


def _resources(template: Template, kind: str) -> dict[str, Any]:
    return dict(template.find_resources(kind))


def _functions(template: Template) -> dict[str, dict[str, Any]]:
    """The three app Lambdas (container images), keyed by their command."""
    out = {}
    for fn in _resources(template, "AWS::Lambda::Function").values():
        props = fn["Properties"]
        if props.get("PackageType") == "Image":
            out[props["ImageConfig"]["Command"][0]] = props
    return out


API = "app.lambda_api.handler"
WORKER = "app.ingestion.lambda_handler.handler"
MIGRATE = "app.migrate_handler.handler"


# --- storage ---


def test_upload_bucket_is_private_encrypted_and_https_only(template: Template) -> None:
    template.has_resource_properties(
        "AWS::S3::Bucket",
        {
            "BucketName": "syllabi-uploads-123456789012",
            "PublicAccessBlockConfiguration": {
                "BlockPublicAcls": True,
                "BlockPublicPolicy": True,
                "IgnorePublicAcls": True,
                "RestrictPublicBuckets": True,
            },
            "BucketEncryption": Match.object_like(
                {
                    "ServerSideEncryptionConfiguration": [
                        {"ServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}
                    ]
                }
            ),
        },
    )
    # A bucket policy denies any request made without TLS.
    policies = json.dumps(_resources(template, "AWS::S3::BucketPolicy"))
    assert '"aws:SecureTransport": "false"' in policies


def test_browser_uploads_are_only_allowed_from_the_site(template: Template) -> None:
    bucket = next(
        b
        for b in _resources(template, "AWS::S3::Bucket").values()
        if b["Properties"].get("BucketName") == "syllabi-uploads-123456789012"
    )
    (rule,) = bucket["Properties"]["CorsConfiguration"]["CorsRules"]
    assert sorted(rule["AllowedMethods"]) == ["GET", "POST"]
    # The CloudFront domain, never "*".
    assert rule["AllowedOrigins"] != ["*"]
    (origin,) = rule["AllowedOrigins"]
    site = next(iter(_resources(template, "AWS::CloudFront::Distribution")))
    assert origin == {"Fn::Join": ["", ["https://", {"Fn::GetAtt": [site, "DomainName"]}]]}


def test_uploads_trigger_the_worker_only_for_user_pdfs(template: Template) -> None:
    notification = json.dumps(_resources(template, "Custom::S3BucketNotifications"))
    assert '"Value": "users/"' in notification
    assert '"Value": ".pdf"' in notification
    assert "s3:ObjectCreated:*" in notification


def test_dynamodb_tables_are_on_demand_with_ttl(template: Template) -> None:
    tables = _resources(template, "AWS::DynamoDB::Table")
    assert len(tables) == 2  # rate limits + answer cache
    for table in tables.values():
        props = table["Properties"]
        assert props["BillingMode"] == "PAY_PER_REQUEST"
        assert props["TimeToLiveSpecification"] == {
            "AttributeName": "expires_at",
            "Enabled": True,
        }


# --- functions ---


def test_three_arm64_container_functions(template: Template) -> None:
    functions = _functions(template)
    assert set(functions) == {API, WORKER, MIGRATE}
    for props in functions.values():
        assert props["Architectures"] == ["arm64"]


def test_api_timeout_fits_inside_api_gateway(template: Template) -> None:
    # API Gateway gives up after 30 s; the function must finish (or fail) before that.
    assert _functions(template)[API]["Timeout"] <= 29


def test_production_settings_and_no_secret_values_in_env(template: Template) -> None:
    for command, props in _functions(template).items():
        env = props["Environment"]["Variables"]
        assert env["APP_ENV"] == "prod", command
        assert "SECRET_IDS" in env, command
        # Lambda environment variables are readable by anyone who can view the function,
        # so secrets must only arrive through Secrets Manager.
        for secret in ("DATABASE_URL", "JWT_SECRET", "ANTHROPIC_API_KEY", "VOYAGE_API_KEY"):
            assert secret not in env, (command, secret)
        assert "ORIGIN_VERIFY_SECRET" not in env, command
        assert "AWS_ENDPOINT_URL" not in env, command  # never LocalStack in production
    api_env = _functions(template)[API]["Environment"]["Variables"]
    assert api_env["EMAIL_BACKEND"] == "ses"
    assert api_env["RATE_LIMIT_BACKEND"] == "dynamodb"
    assert api_env["ANSWER_CACHE_BACKEND"] == "dynamodb"


def test_each_function_only_loads_secrets_it_may_read(template: Template) -> None:
    # A function that loads a secret it has no permission for crashes on start-up: the
    # first deploy failed this way when Migrate tried to read the origin secret.
    functions = _functions(template)

    def secret_ids(command: str) -> str:
        return json.dumps(functions[command]["Environment"]["Variables"]["SECRET_IDS"])

    # The origin secret is created by the stack, so its name shows up as a reference to
    # its logical id rather than as the literal "syllabi/origin-verify".
    origin = "OriginVerifySecret"
    assert "syllabi/app" in secret_ids(API)
    assert origin in secret_ids(API)
    for command in (WORKER, MIGRATE):
        assert "syllabi/app" in secret_ids(command), command
        assert origin not in secret_ids(command), command


def test_queued_jobs_retry_only_failures_then_go_to_a_dead_letter_queue(
    template: Template,
) -> None:
    template.has_resource_properties(
        "AWS::Lambda::EventSourceMapping",
        {"BatchSize": 1, "FunctionResponseTypes": ["ReportBatchItemFailures"]},
    )
    template.has_resource_properties(
        "AWS::SQS::Queue",
        {"RedrivePolicy": Match.object_like({"maxReceiveCount": 3})},
    )


def test_migrations_run_during_deploy(template: Template) -> None:
    template.resource_count_is("Custom::Trigger", 1)


# --- API and CDN ---


def test_api_gateway_has_a_global_throttle(template: Template) -> None:
    template.has_resource_properties(
        "AWS::ApiGatewayV2::Stage",
        {
            "StageName": "$default",
            "DefaultRouteSettings": Match.object_like(
                {
                    "ThrottlingRateLimit": Match.any_value(),
                    "ThrottlingBurstLimit": Match.any_value(),
                }
            ),
        },
    )


def _distribution(template: Template) -> dict[str, Any]:
    (dist,) = _resources(template, "AWS::CloudFront::Distribution").values()
    config: dict[str, Any] = dist["Properties"]["DistributionConfig"]
    return config


def test_site_is_https_only(template: Template) -> None:
    config = _distribution(template)
    assert config["DefaultCacheBehavior"]["ViewerProtocolPolicy"] == "redirect-to-https"
    for behavior in config["CacheBehaviors"]:
        assert behavior["ViewerProtocolPolicy"] in ("redirect-to-https", "https-only")


def test_api_requests_go_through_cloudfront_uncached_with_the_origin_secret(
    template: Template,
) -> None:
    config = _distribution(template)
    (api,) = [b for b in config["CacheBehaviors"] if b["PathPattern"] == "/api/*"]
    # Managed "CachingDisabled" policy: answers are per user and must never be shared.
    assert api["CachePolicyId"] == "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
    assert "POST" in api["AllowedMethods"] and "DELETE" in api["AllowedMethods"]
    # The viewer-request function stamps the real client IP for per-IP rate limits.
    assert api["FunctionAssociations"][0]["EventType"] == "viewer-request"

    api_origin = next(o for o in config["Origins"] if o["Id"] == api["TargetOriginId"])
    headers = {h["HeaderName"]: h["HeaderValue"] for h in api_origin["OriginCustomHeaders"]}
    # The secret is resolved by CloudFormation from Secrets Manager, never written here.
    assert "resolve:secretsmanager" in json.dumps(headers["x-origin-verify"])
    assert api_origin["CustomOriginConfig"]["OriginProtocolPolicy"] == "https-only"


def test_security_headers_are_set(template: Template) -> None:
    policy = json.dumps(_resources(template, "AWS::CloudFront::ResponseHeadersPolicy"))
    assert "Strict-Transport-Security" in policy or "StrictTransportSecurity" in policy
    assert "default-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy
    # The browser may talk to S3 only for the user's own presigned uploads and PDFs.
    assert "syllabi-uploads-123456789012.s3.amazonaws.com" in policy


def test_viewer_ip_function_overwrites_the_header() -> None:
    source = (Path(__file__).parents[1] / "syllabi_infra/functions/viewer_ip.js").read_text()
    # Assigning (not appending) means a client-supplied x-viewer-ip never survives.
    assert "headers['x-viewer-ip'] = { value: event.viewer.ip }" in source


# --- email ---


def test_ses_sender_identity_is_created(template: Template) -> None:
    template.has_resource_properties(
        "AWS::SES::EmailIdentity", {"EmailIdentity": "sender@example.com"}
    )


# --- GitHub deploy role ---


def test_github_role_trusts_only_this_repo_and_branch(github_template: Template) -> None:
    (role,) = _resources(github_template, "AWS::IAM::Role").values()
    (statement,) = role["Properties"]["AssumeRolePolicyDocument"]["Statement"]
    assert statement["Action"] == "sts:AssumeRoleWithWebIdentity"
    assert statement["Condition"]["StringEquals"] == {
        "token.actions.githubusercontent.com:aud": "sts.amazonaws.com",
        # Matches what GitHub really sends for a repo with immutable subjects on; the old
        # "repo:owner/repo:..." form was refused at deploy time (AssumeRoleWithWebIdentity).
        "token.actions.githubusercontent.com:sub": "repo:owner@111/repo@222:ref:refs/heads/main",
    }


def test_github_role_can_only_assume_the_cdk_deploy_roles(github_template: Template) -> None:
    policies = _resources(github_template, "AWS::IAM::Policy")
    statements = [
        s for p in policies.values() for s in p["Properties"]["PolicyDocument"]["Statement"]
    ]
    assert [s["Action"] for s in statements] == ["sts:AssumeRole"]
    assert "role/cdk-syllabi-*-123456789012-us-east-1" in json.dumps(statements[0]["Resource"])
