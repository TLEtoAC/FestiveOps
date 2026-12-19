"""Lab operator | Read-only AWS readiness checks that omit account and credit IDs."""

from datetime import UTC, datetime

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from .sale import settings


def probe(operation):
    """Execute one read and report only its sanitized summary or AWS error code."""
    try:
        return operation()
    except ClientError as error:
        return error.response["Error"]["Code"]
    except BotoCoreError as error:
        return type(error).__name__


def inspect_account(session, stack):
    """Check the selected account without creating resources or printing credentials.

    Return independent observations, including errors, so a billing denial cannot
    hide a missing bootstrap. Successful reads never authorize a deployment.
    """
    identity = probe(lambda: session.client("sts").get_caller_identity())
    if not isinstance(identity, dict):
        return {"STS": identity}
    account = identity["Account"]
    billing_region = "us-east-1"  # Commercial partition billing API endpoint.
    month = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def _credits():
        response = session.client("billing", region_name=billing_region).get_credits(
            accountId=account, startDate=month)
        return [(item.get("remainingAmount"), str(item.get("endDate")), item.get("creditStatus"))
                for item in response["credits"]]

    return {
        "STS": "authenticated",
        "Region": session.region_name,
        "Credits (balance, expiration, status)": probe(_credits),
        "Budgets visible (first page)": probe(lambda: len(session.client(
            "budgets", region_name=billing_region).describe_budgets(AccountId=account).get("Budgets", []))),
        "CloudFormation": probe(lambda: session.client("cloudformation").describe_stacks(
            StackName=stack)["Stacks"][0]["StackStatus"]),
        "Bootstrap version": probe(lambda: session.client("ssm").get_parameter(
            Name="/cdk-bootstrap/hnb659fds/version")["Parameter"]["Value"]),
        "ECS discovery": probe(lambda: bool(session.client("ecs").list_clusters(maxResults=1)
                                            .get("ResponseMetadata"))),
        "Fargate On-Demand vCPU quota": probe(lambda: session.client("service-quotas").get_service_quota(
            ServiceCode="fargate", QuotaCode="L-3032A538")["Quota"]["Value"]),
    }


if __name__ == "__main__":
    for check, result in inspect_account(boto3.Session(), settings().stack).items():
        print(check, result)
