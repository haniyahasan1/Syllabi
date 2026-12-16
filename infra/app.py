"""CDK entry point: `npx aws-cdk deploy <stack>` from this directory (see README.md)."""

import os
import sys
from pathlib import Path

import aws_cdk as cdk

from syllabi_infra.app_stack import SyllabiStack
from syllabi_infra.github_stack import GithubDeployStack

REPO = "haniyahasan1/Syllabi"
# The `sub` prefix GitHub signs for this repo (immutable form: names plus numeric ids, which
# are public). Look it up with: gh api repos/haniyahasan1/Syllabi/actions/oidc/customization/sub
GITHUB_SUBJECT_PREFIX = "repo:haniyahasan1@167656348/Syllabi@1494430164"
WEB_DIST = Path(__file__).resolve().parents[1] / "web" / "dist"


def required(name: str, hint: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        sys.exit(f"{name} is not set. {hint}")
    return value


# Account and region come from the AWS credentials in use (`aws login`, or OIDC in CI).
env = cdk.Environment(account=os.environ.get("CDK_DEFAULT_ACCOUNT"), region="us-east-1")
app = cdk.App()

GithubDeployStack(
    app,
    "SyllabiGithub",
    env=env,
    repo=REPO,
    subject_prefix=GITHUB_SUBJECT_PREFIX,
    branch="main",
)

if not (WEB_DIST / "index.html").exists():
    sys.exit("web/dist is missing. Build the web app first: cd web && npm run build")

SyllabiStack(
    app,
    "Syllabi",
    env=env,
    # Kept out of the repository: it's a personal address. Locally an env var; in CI the
    # SES_SENDER repository secret.
    ses_sender=required("SYLLABI_SES_SENDER", "Set it to the email address codes come from."),
    app_secret_name="syllabi/app",  # noqa: S106 (a name, not a value)
    web_dist=str(WEB_DIST),
)

app.synth()
