"""Evaluation | Verify deployment permissions offline without touching AWS."""

import json
from pathlib import Path

import pytest

from infra.cdk_cli import local_cli
from infra.execution import execution_statements


def test_execution_scope():
    """Never allow unbounded task roles or passing a role to arbitrary services."""
    grants = execution_statements()
    assert len(json.dumps(grants, separators=(",", ":"))) < 10240
    for statement in grants:
        for action in statement["Action"]:
            assert "*" not in action
            if action.startswith("iam:"):
                assert statement["Resource"] != "*"
                assert action not in ("iam:AttachRolePolicy", "iam:DeleteRolePermissionsBoundary")
            if action == "iam:CreateRole":
                boundary = statement["Condition"]["ArnEquals"]["iam:PermissionsBoundary"]["Fn::Sub"]
                assert boundary.endswith("policy/FestiveOpsTaskBoundary-ap-south-1")
            if action == "iam:PassRole":
                assert statement["Condition"]["StringEquals"]["iam:PassedToService"] == "ecs-tasks.amazonaws.com"


def test_task_cleanup_scope():
    """Allow regional deregistration without widening service updates or deletion."""
    grants = execution_statements()
    action = "ecs:DeregisterTaskDefinition"
    grant, = [s for s in grants if action in s["Action"]]
    assert grant == dict(Effect="Allow", Action=[action], Resource="*",
                         Condition={"StringEquals": {"aws:RequestedRegion": "ap-south-1"}})
    for op in ("ecs:UpdateService", "ecs:DeleteService", "ecs:DeleteCluster"):
        scoped, = [s for s in grants if op in s["Action"]]
        assert scoped["Resource"] != "*"


@pytest.mark.skipif(not local_cli().is_file(), reason="local CDK CLI required")
def test_bootstrap_template():
    """Check dedicated trust, small resource footprint and stack-scoped deployment."""
    from infra.bootstrap import render

    template = render()
    resources = template["Resources"]
    image, = resources["ContainerAssetsRepository"]["Properties"]["RepositoryPolicyText"]["Statement"]
    assert image["Principal"] == {"Service": "lambda.amazonaws.com"}
    assert set(image["Action"]) == {"ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"}
    assert image["Condition"]["ArnLike"]["aws:SourceArn"]["Fn::Sub"] == (
        "arn:aws:lambda:ap-south-1:${AWS::AccountId}:function:FestiveOps-Intake-*")
    assert "AdministratorAccess" not in json.dumps(template)
    assert "ReadOnlyAccess" not in json.dumps(template)
    assert "ap-south-1" in str(template["Rules"]["MumbaiOnly"])
    assert {r["Type"] for r in resources.values()} == {
        "AWS::IAM::Role", "AWS::IAM::ManagedPolicy", "AWS::IAM::Policy", "AWS::SSM::Parameter",
        "AWS::S3::Bucket", "AWS::S3::BucketPolicy", "AWS::ECR::Repository"}
    assert resources["DeployAccess"]["Properties"]["Users"] == [{"Ref": "Operator"}]
    for name in ("DeploymentActionRole", "ImagePublishingRole", "FilePublishingRole", "LookupRole"):
        trust = resources[name]["Properties"]["AssumeRolePolicyDocument"]["Statement"]
        assert len(trust) == 1 and "user/${Operator}" in str(trust[0]["Condition"])
    policy = resources["DeploymentActionRole"]["Properties"]["Policies"][0]["PolicyDocument"]
    for grant in policy["Statement"]:
        if "cloudformation:CreateChangeSet" in grant["Action"]:
            assert grant["Resource"]["Fn::Sub"].endswith("stack/FestiveOps-Sale/*")
