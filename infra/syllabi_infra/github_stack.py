"""Lets GitHub Actions deploy without any stored AWS keys (OIDC).

GitHub signs a short-lived token for each workflow run; AWS trusts it only for this
repository's main branch and swaps it for 1-hour credentials. The role itself can do one
thing: assume the CDK bootstrap roles, which `cdk deploy` uses for the actual changes.

Deployed once, by hand: `npx aws-cdk deploy SyllabiGithub` (see infra/README.md).
"""

import aws_cdk as cdk
from aws_cdk import aws_iam as iam
from constructs import Construct

GITHUB_OIDC_URL = "https://token.actions.githubusercontent.com"
GITHUB_ISSUER = "token.actions.githubusercontent.com"
# Must match `cdk bootstrap --qualifier` (cdk.json): the bootstrap roles are named
# cdk-<qualifier>-<kind>-<account>-<region>.
CDK_QUALIFIER = "syllabi"


class GithubDeployStack(cdk.Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        repo: str,
        subject_prefix: str,
        branch: str,
        **kwargs: object,
    ) -> None:
        """`subject_prefix` is the start of the `sub` claim GitHub signs for this repo:
        `gh api repos/<owner>/<repo>/actions/oidc/customization/sub` prints it as
        `sub_claim_prefix` (with immutable subjects on, it carries the owner and repo ids)."""
        super().__init__(scope, construct_id, **kwargs)  # type: ignore[arg-type]

        provider = iam.OidcProviderNative(
            self, "GithubOidc", url=GITHUB_OIDC_URL, client_ids=["sts.amazonaws.com"]
        )

        role = iam.Role(
            self,
            "DeployRole",
            role_name="syllabi-github-deploy",
            description=f"GitHub Actions deploys from {repo}@{branch}",
            max_session_duration=cdk.Duration.hours(1),
            assumed_by=iam.WebIdentityPrincipal(
                provider.oidc_provider_arn,
                conditions={
                    # Exact match: other repos, other branches, forks and pull requests
                    # all get a different `sub` and are refused. The ids in the immutable
                    # form also refuse a look-alike repo re-created under the same name.
                    "StringEquals": {
                        f"{GITHUB_ISSUER}:aud": "sts.amazonaws.com",
                        f"{GITHUB_ISSUER}:sub": f"{subject_prefix}:ref:refs/heads/{branch}",
                    }
                },
            ),
        )
        role.add_to_policy(
            iam.PolicyStatement(
                actions=["sts:AssumeRole"],
                resources=[
                    f"arn:aws:iam::{self.account}:role/cdk-{CDK_QUALIFIER}-*-{self.account}-{self.region}"
                ],
            )
        )

        cdk.CfnOutput(self, "DeployRoleArn", value=role.role_arn)
