"""Phase 3 | Render a dedicated Mumbai CDKToolkit for administrator review, offline."""

import json
import subprocess
from pathlib import Path

import yaml

from .cdk_cli import resolve_cli
from .execution import execution_statements


def _sub(text):
    return {"Fn::Sub": text}


def _allow(actions, resource="*", **extra):
    return dict(Effect="Allow", Action=actions.split(), Resource=resource, **extra)


def _doc(statements):
    return dict(Version="2012-10-17", Statement=statements)


def _policy(name, statements):
    return dict(PolicyName=name, PolicyDocument=_doc(statements))


def render():
    """Adapt CDK CLI v34 resources without administrator grants or customer KMS keys."""
    cli = resolve_cli()
    source = subprocess.check_output([cli, "bootstrap", "--show-template"], text=True)
    base = yaml.safe_load(source)
    if base["Outputs"]["BootstrapVersion"]["Value"] != "34":
        raise ValueError("Review changed CDK bootstrap resources first")
    roles = ["FilePublishingRole", "ImagePublishingRole", "DeploymentActionRole", "LookupRole"]
    res = {k: base["Resources"][k] for k in [
        *roles, "CloudFormationExecutionRole", "FilePublishingRoleDefaultPolicy",
        "ImagePublishingRoleDefaultPolicy", "StagingBucket", "StagingBucketPolicy",
        "ContainerAssetsRepository", "CdkBootstrapVersion"]}
    bucket = res["StagingBucket"]["Properties"]
    bucket["BucketName"] = bucket["BucketName"]["Fn::If"][2]
    bucket["PublicAccessBlockConfiguration"] = bucket["PublicAccessBlockConfiguration"]["Fn::If"][1]
    bucket.pop("AccessControl")
    bucket["BucketEncryption"] = dict(ServerSideEncryptionConfiguration=[
        dict(ServerSideEncryptionByDefault=dict(SSEAlgorithm="AES256"))])
    repo = res["ContainerAssetsRepository"]["Properties"]
    repo["RepositoryName"] = repo["RepositoryName"]["Fn::If"][2]
    repo["RepositoryPolicyText"] = _doc([dict(
        Sid="AllowFestiveOpsIntakeImages", Effect="Allow",
        Principal={"Service": "lambda.amazonaws.com"},
        Action=["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"],
        Condition={"ArnLike": {"aws:SourceArn": _sub(
            "arn:aws:lambda:ap-south-1:${AWS::AccountId}:function:FestiveOps-Intake-*")}},
    )])
    files = res["FilePublishingRoleDefaultPolicy"]["Properties"]["PolicyDocument"]["Statement"]
    files[:] = [s for s in files if not any(a.startswith("kms:") for a in s["Action"])]
    for role in roles + ["CloudFormationExecutionRole"]:
        props = res[role]["Properties"]
        props.pop("ManagedPolicyArns", None)
        props.pop("PermissionsBoundary", None)
        if role in roles:
            props["AssumeRolePolicyDocument"] = _doc([dict(Effect="Allow",
                Principal={"AWS": _sub("arn:aws:iam::${AWS::AccountId}:root")},
                Action=["sts:AssumeRole", "sts:TagSession"],
                Condition={"ArnEquals": {"aws:PrincipalArn": _sub("arn:aws:iam::${AWS::AccountId}:user/${Operator}")}})])
    stack = _sub("arn:aws:cloudformation:ap-south-1:${AWS::AccountId}:stack/FestiveOps-Sale/*")
    toolkit = _sub("arn:aws:cloudformation:ap-south-1:${AWS::AccountId}:stack/CDKToolkit/*")
    version = _sub("arn:aws:ssm:ap-south-1:${AWS::AccountId}:parameter/cdk-bootstrap/${Qualifier}/version")
    region = {"StringEquals": {"aws:RequestedRegion": "ap-south-1"}}
    read = [_allow("cloudformation:DescribeStacks cloudformation:DescribeStackEvents "
                   "cloudformation:ListStackResources cloudformation:GetTemplate", [stack, toolkit]),
            _allow("ssm:GetParameter ssm:GetParameters", version)]
    lookup = _allow("ec2:DescribeAvailabilityZones", Condition=region)
    res["LookupRole"]["Properties"]["Policies"] = [_policy("Lookup", [lookup, *read])]
    deploy = res["DeploymentActionRole"]["Properties"]
    deploy["Policies"] = [_policy("SaleDeployment", [*read, lookup,
        _allow("cloudformation:CreateChangeSet cloudformation:DeleteChangeSet "
               "cloudformation:ExecuteChangeSet cloudformation:DescribeChangeSet "
               "cloudformation:CreateStack cloudformation:UpdateStack cloudformation:RollbackStack "
               "cloudformation:ContinueUpdateRollback cloudformation:DescribeStackResources "
               "cloudformation:DescribeStackResource cloudformation:ListChangeSets", stack),
        _allow("cloudformation:GetTemplateSummary cloudformation:ValidateTemplate", Condition=region),
        _allow("iam:PassRole", _sub("${CloudFormationExecutionRole.Arn}"),
               Condition={"StringEquals": {"iam:PassedToService": "cloudformation.amazonaws.com"}}),
        _allow("s3:GetObject* s3:GetBucket* s3:ListBucket",
               [_sub("${StagingBucket.Arn}"), _sub("${StagingBucket.Arn}/*")])])]
    res["CloudFormationExecutionRole"]["Properties"]["Policies"] = [
        _policy("SaleResources", execution_statements())]
    res["TaskBoundary"] = dict(Type="AWS::IAM::ManagedPolicy", Properties=dict(
        ManagedPolicyName="FestiveOpsTaskBoundary-ap-south-1", PolicyDocument=_doc([
            _allow("ecr:GetAuthorizationToken", Condition=region),
            _allow("ecr:BatchCheckLayerAvailability ecr:GetDownloadUrlForLayer ecr:BatchGetImage",
                   _sub("${ContainerAssetsRepository.Arn}")),
            _allow("logs:CreateLogStream logs:PutLogEvents",
                   _sub("arn:aws:logs:ap-south-1:${AWS::AccountId}:log-group:FestiveOps-Sale-Logs*:*")),
            _allow("dynamodb:GetItem",
                   _sub("arn:aws:dynamodb:ap-south-1:${AWS::AccountId}:table/FestiveOps-Sale-Routing*")),
            _allow("dynamodb:GetItem dynamodb:PutItem",
                   _sub("arn:aws:dynamodb:ap-south-1:${AWS::AccountId}:table/FestiveOps-Sale-SyntheticOrders*")),
            _allow("cloudwatch:PutMetricData", Condition={"StringEquals": {
                "aws:RequestedRegion": "ap-south-1", "cloudwatch:namespace": "FestiveOps/FestiveOps-Sale"}})])))
    res["DeployAccess"] = dict(Type="AWS::IAM::ManagedPolicy", Properties=dict(
        Users=[{"Ref": "Operator"}], PolicyDocument=_doc([*read,
            _allow("sts:AssumeRole sts:TagSession", [_sub("${"+r+".Arn}") for r in roles]),
            _allow("cloudformation:DeleteStack", stack)])))
    outputs = {k: v for k,v in base["Outputs"].items() if k != "FileAssetKeyArn"}
    outputs["Variant"] = {"Value": {"Ref": "BootstrapVariant"}}
    return dict(Description="FestiveOps isolated CDK bootstrap for Mumbai, CDK CLI 2.1151.0",
        Parameters=dict(Operator=dict(Type="String", AllowedPattern="[a-zA-Z0-9+=,.@_-]+"),
            Qualifier=dict(Type="String", Default="hnb659fds", AllowedValues=["hnb659fds"]),
            BootstrapVariant=dict(Type="String", Default="FestiveOps-Mumbai-v1")),
        Rules={"MumbaiOnly": {"Assertions": [{"Assert": {"Fn::Equals": [
            {"Ref": "AWS::Region"}, "ap-south-1"]}, "AssertDescription": "Mumbai only"}]}},
        Resources=res, Outputs=outputs)


if __name__ == "__main__":
    print(json.dumps(render(), indent=2))
