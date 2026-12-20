"""Split administrative IAM resources from the disposable intake CloudFormation stack."""

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from .control import build

REGION = "ap-south-1"
STACK = "FestiveOps-Intake"
ACCESS = "FestiveOps-IntakeAccess"
DEPLOY = "FestiveOpsIntakeDeploy"
EXEC = "FestiveOpsIntakeCloudFormation"
FUNCTIONS = ("Worker", "Operator", "Actuator")


def allow(actions, resource, **fields):
    """Build a scoped IAM allow statement."""
    return dict(Effect="Allow", Action=actions.split(), Resource=resource, **fields)


def document(statements):
    """Wrap statements in an IAM policy."""
    return {"Version": "2012-10-17", "Statement": statements}


def role(name, principal, statements):
    """Define a named role with one inline policy."""
    trust = document(
        [{"Effect": "Allow", "Principal": principal, "Action": "sts:AssumeRole"}]
    )
    return {
        "Type": "AWS::IAM::Role",
        "Properties": {
            "RoleName": name,
            "AssumeRolePolicyDocument": trust,
            "Policies": [
                {"PolicyName": "IntakeOnly", "PolicyDocument": document(statements)}
            ],
        },
    }


def arn(service, account, resource):
    """Construct a Mumbai resource ARN."""
    return f"arn:aws:{service}:{REGION}:{account}:{resource}"


def repo(account):
    """Return the bootstrap image repository name."""
    return f"cdk-hnb659fds-container-assets-{account}-{REGION}"


def setup(account, user, secret):
    """Generate the one-time admin stack. No deployment authority over IAM or other stacks."""
    if not re.fullmatch(r"[0-9]{12}", account) or not re.fullmatch(
        r"[\w+=,.@-]+", user
    ):
        raise ValueError("Check account and IAM user")
    if not re.fullmatch(
        arn("secretsmanager", account, "secret:FestiveOps/Groq-[a-zA-Z0-9]{6}"), secret
    ):
        raise ValueError("Expected the exact Groq secret ARN")
    iam = f"arn:aws:iam::{account}:"
    target = arn("cloudformation", account, f"stack/{STACK}/*")
    service = iam + "role/" + EXEC
    prefix = STACK + "-"
    resources = {
        "Api": {
            "Type": "AWS::ApiGatewayV2::Api",
            "Properties": {"Name": "FestiveOps-Operator", "ProtocolType": "HTTP"},
        }
    }
    resources["Deploy"] = role(
        DEPLOY,
        {"AWS": iam + "user/" + user},
        [
            allow(
                "cloudformation:DescribeStacks cloudformation:DescribeStackEvents cloudformation:GetTemplate "
                "cloudformation:ListStackResources",
                target,
            ),
            allow(
                "cloudformation:CreateStack cloudformation:UpdateStack cloudformation:DeleteStack",
                target,
                Condition={"ArnEquals": {"cloudformation:RoleArn": service}},
            ),
            allow(
                "iam:PassRole",
                service,
                Condition={
                    "StringEquals": {
                        "iam:PassedToService": "cloudformation.amazonaws.com"
                    }
                },
            ),
            allow(
                "execute-api:Invoke",
                [
                    {"Fn::Sub": arn("execute-api", account, "${Api}/$default/" + path)}
                    for path in ("GET/v1/incidents/*", "POST/v1/incidents/*/stop")
                ],
            ),
        ],
    )
    image = arn("ecr", account, "repository/" + repo(account))
    log = arn("logs", account, "log-group:" + prefix + "*")
    functions = [arn("lambda", account, "function:" + prefix + n) for n in FUNCTIONS]
    rules = arn("events", account, "rule/" + prefix + "*")
    resources["Execution"] = role(
        EXEC,
        {"Service": "cloudformation.amazonaws.com"},
        [
            allow(
                "iam:PassRole",
                [iam + "role/" + prefix + n for n in FUNCTIONS],
                Condition={
                    "StringEquals": {"iam:PassedToService": "lambda.amazonaws.com"}
                },
            ),
            allow(
                "lambda:CreateFunction lambda:UpdateFunctionCode lambda:UpdateFunctionConfiguration "
                "lambda:GetFunction lambda:GetFunctionConfiguration lambda:DeleteFunction lambda:ListTags "
                "lambda:TagResource lambda:UntagResource lambda:AddPermission lambda:RemovePermission "
                "lambda:GetPolicy lambda:PutFunctionConcurrency lambda:DeleteFunctionConcurrency "
                "lambda:GetFunctionConcurrency",
                functions,
            ),
            allow(
                "ecr:BatchGetImage ecr:GetDownloadUrlForLayer ecr:GetRepositoryPolicy",
                image,
            ),
            allow(
                "events:PutRule events:DescribeRule events:DeleteRule events:PutTargets events:RemoveTargets "
                "events:ListTargetsByRule events:ListTagsForResource events:TagResource events:UntagResource",
                rules,
            ),
            allow(
                "sqs:CreateQueue sqs:GetQueueAttributes sqs:SetQueueAttributes sqs:DeleteQueue sqs:GetQueueUrl "
                "sqs:ListQueueTags sqs:TagQueue sqs:UntagQueue",
                arn("sqs", account, prefix + "*"),
            ),
            allow(
                "dynamodb:CreateTable dynamodb:UpdateTable dynamodb:DeleteTable dynamodb:DescribeTable "
                "dynamodb:DescribeContinuousBackups dynamodb:DescribeTimeToLive dynamodb:ListTagsOfResource "
                "dynamodb:TagResource dynamodb:UntagResource",
                arn("dynamodb", account, "table/" + prefix + "*"),
            ),
            allow(
                "cloudwatch:PutMetricAlarm cloudwatch:DeleteAlarms cloudwatch:DescribeAlarms "
                "cloudwatch:TagResource cloudwatch:UntagResource cloudwatch:ListTagsForResource",
                arn("cloudwatch", account, "alarm:" + prefix + "*"),
            ),
            allow(
                "logs:CreateLogGroup logs:DeleteLogGroup logs:PutRetentionPolicy logs:DeleteRetentionPolicy "
                "logs:TagResource logs:UntagResource logs:ListTagsForResource logs:ListTagsLogGroup "
                "logs:TagLogGroup logs:UntagLogGroup",
                log,
            ),
            allow(
                "logs:DescribeLogGroups",
                "*",
                Condition={"StringEquals": {"aws:RequestedRegion": REGION}},
            ),
            allow(
                "apigateway:GET apigateway:POST apigateway:PATCH apigateway:DELETE apigateway:TagResource apigateway:UntagResource",
                [
                    {"Fn::Sub": f"arn:aws:apigateway:{REGION}::/apis/${{Api}}/{part}"}
                    for path in ("routes", "integrations", "stages")
                    for part in (path, path + "/*")
                ],
            ),
        ],
    )
    # Use the CDK-generated runtime grants, replacing disposable physical IDs with lab-only patterns.
    cfg = json.loads(Path("docs/control-fixture.json").read_text())
    cfg.update(
        account=account, secret=secret, mode="execute", authorize="FestiveOps-Sale"
    )
    with TemporaryDirectory() as directory:
        build(cfg, Path(directory))
        template = json.loads((Path(directory) / f"{STACK}.template.json").read_text())
    refs = {
        k: arn("dynamodb", account, "table/" + prefix + k + "*")
        for k in ("Incidents", "Receipts")
    }
    refs["Alerts"] = arn("sqs", account, prefix + "Alerts")
    for key, item in template["Resources"].items():
        if item["Type"] == "AWS::Lambda::Function":
            refs[key] = next(f for f in functions if key.startswith(f.split("-")[-1]))

    def resolve(value):
        """Replace runtime resource references with their permitted ARN patterns."""
        if isinstance(value, list):
            return [resolve(v) for v in value]
        if isinstance(value, dict):
            if "Fn::GetAtt" in value:
                return refs[value["Fn::GetAtt"][0]]
            if "Fn::Join" in value:
                sep, parts = value["Fn::Join"]
                return sep.join(resolve(parts))
            return {k: resolve(v) for k, v in value.items()}
        if isinstance(value, str):
            for key in (
                "Cluster",
                "CheckoutService",
                "PrimaryService",
                "StandbyService",
                "Routing",
            ):
                value = value.replace(
                    cfg["outputs"][
                        key
                        + (
                            "Name"
                            if key == "Cluster"
                            else "Table"
                            if key == "Routing"
                            else ""
                        )
                    ],
                    "FestiveOps-Sale-" + key + "*",
                )
        return value

    for name in FUNCTIONS:
        (policy,) = [
            v["Properties"]["PolicyDocument"]
            for k, v in template["Resources"].items()
            if k.startswith(name) and v["Type"] == "AWS::IAM::Policy"
        ]
        statements = resolve(policy["Statement"])
        statements.extend(
            [
                allow(
                    "logs:CreateLogStream logs:PutLogEvents",
                    arn("logs", account, "log-group:" + prefix + name + "Logs*:*"),
                ),
                allow("ecr:BatchGetImage ecr:GetDownloadUrlForLayer", image),
            ]
        )
        resources[name] = role(
            prefix + name, {"Service": "lambda.amazonaws.com"}, statements
        )
    return {
        "Description": "FestiveOps intake deployment and runtime roles for Mumbai",
        "Rules": {
            "Mumbai": {
                "Assertions": [
                    {"Assert": {"Fn::Equals": [{"Ref": "AWS::Region"}, REGION]}}
                ]
            }
        },
        "Resources": resources,
        "Outputs": {
            "ApiId": {"Value": {"Ref": "Api"}, "Export": {"Name": ACCESS + "-ApiId"}}
        },
    }


def workload(template, account, mode, unreserved):
    """Bind an ephemeral stack to the pre-provisioned API and fixed runtime roles."""
    if mode not in ("observe", "dry_run", "execute"):
        raise ValueError("Unknown mode")
    if unreserved < 2 and mode == "execute":
        raise ValueError(
            "Execution requires concurrent worker and actuator capacity"
        )
    api = {"Fn::ImportValue": ACCESS + "-ApiId"}

    def bind(value):
        """Replace the API reference with the administrative stack export."""
        if value == {"Ref": "OperatorApi"}:
            return api
        if isinstance(value, dict):
            return {k: bind(v) for k, v in value.items()}
        if isinstance(value, list):
            return [bind(v) for v in value]
        return value

    resources = {}
    for key, item in template["Resources"].items():
        if item["Type"].startswith("AWS::IAM::") or key == "OperatorApi":
            continue
        entry = bind(item)
        if item["Type"] == "AWS::Lambda::Function":
            (name,) = [n for n in FUNCTIONS if key.startswith(n)]
            props = entry["Properties"]
            props["FunctionName"] = STACK + "-" + name
            props["Role"] = f"arn:aws:iam::{account}:role/{STACK}-{name}"
            entry.pop("DependsOn", None)
            if name == "Actuator" and props["Timeout"] > 20:
                raise ValueError("Actuator timeout exceeds the write lease safety limit")
            if unreserved < 103:
                props.pop("ReservedConcurrentExecutions")
        resources[key] = entry
    outputs = {k: template["Outputs"][k] for k in ("TableName", "QueueUrl")}
    outputs["Endpoint"] = {
        "Value": {
            "Fn::Join": ["", ["https://", api, f".execute-api.{REGION}.amazonaws.com"]]
        }
    }
    return {"Resources": resources, "Outputs": outputs}
