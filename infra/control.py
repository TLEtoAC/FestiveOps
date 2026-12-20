"""Synthesize an optional incident control plane from exact sale stack outputs."""

import argparse
import json
import re
import shutil
import tempfile
from pathlib import Path

from aws_cdk import CfnOutput, Duration, RemovalPolicy, aws_logs as logs
from aws_cdk import aws_apigatewayv2 as api, aws_dynamodb as db, aws_events as events
from aws_cdk import aws_events_targets as targets, aws_iam as iam, aws_lambda as fn

from .intake import synthesize


def _image(scope, name, handler, env, directory, timeout):
    code = fn.DockerImageCode.from_image_asset(directory, cmd=[handler])
    group = logs.LogGroup(scope, name + "Logs", retention=logs.RetentionDays.THREE_DAYS,
                          removal_policy=RemovalPolicy.DESTROY)
    return fn.DockerImageFunction(scope, name, code=code, environment=env, log_group=group,
        timeout=Duration.seconds(timeout), memory_size=1024, reserved_concurrent_executions=1)


def attach(stack, table, queue, alarms, account, config, directory):
    """Keep actuator resources out of observe and dry-run assemblies."""
    out = config["outputs"]
    mode = config["mode"]
    if mode not in ("observe", "dry_run", "execute"):
        raise ValueError("Unknown operation mode")
    if mode == "execute" and config.get("authorize") != "FestiveOps-Sale":
        raise ValueError("Explicit lab execution authorization required")
    prefix = f"arn:aws:secretsmanager:ap-south-1:{account}:secret:"
    if not re.fullmatch(prefix + r"FestiveOps/[A-Za-z0-9_-]+", config["secret"]):
        raise ValueError("Expected dedicated model secret ARN")
    for key in ("ClusterName", "PrimaryService", "CheckoutService", "StandbyService", "RoutingTable"):
        if not re.fullmatch(r"FestiveOps-Sale-[A-Za-z0-9_-]+", out[key]):
            raise ValueError("Unexpected sale resource")
    env = dict(INCIDENTS_TABLE=table.ref, ECS_CLUSTER=out["ClusterName"], ALB=out["AlbDimension"],
        PAYMENT_SERVICE=out["PrimaryService"], CHECKOUT_SERVICE=out["CheckoutService"],
        STANDBY_SERVICE=out["StandbyService"], ROUTING_TABLE=out["RoutingTable"], TARGETS=out["Targets"],
        EXPIRES=str(int(config["expires"])), MAINTENANCE="false" if config.get("maintenance") is False else "true")
    services = [f"arn:aws:ecs:ap-south-1:{account}:service/{env['ECS_CLUSTER']}/{env[key + '_SERVICE']}"
                for key in ("CHECKOUT", "PAYMENT", "STANDBY")]
    route = f"arn:aws:dynamodb:ap-south-1:{account}:table/{env['ROUTING_TABLE']}"

    def _grant(role, actions, *resources):
        role.add_to_role_policy(iam.PolicyStatement(actions=actions.split(), resources=list(resources)))

    def _reads(role):
        _grant(role, "ecs:DescribeServices", *services)
        _grant(role, "elasticloadbalancing:DescribeTargetHealth cloudwatch:GetMetricData", "*")
        _grant(role, "dynamodb:GetItem", route, table.attr_arn)

    if mode == "execute":
        receipts = db.CfnTable(stack, "Receipts", billing_mode="PAY_PER_REQUEST",
            attribute_definitions=[db.CfnTable.AttributeDefinitionProperty(attribute_name=k, attribute_type="S")
                                   for k in ("pk", "sk")],
            key_schema=[db.CfnTable.KeySchemaProperty(attribute_name=k, key_type=t)
                        for k, t in (("pk", "HASH"), ("sk", "RANGE"))])
        actuator = _image(stack, "Actuator", "festiveops.runtime.actuate",
                          env | dict(RECEIPTS_TABLE=receipts.ref), directory, 20)
        _reads(actuator)
        _grant(actuator, "ecs:UpdateService", *services[:2])
        _grant(actuator, "dynamodb:GetItem dynamodb:PutItem", receipts.attr_arn)
        actuator.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:UpdateItem"], resources=[route],
            conditions={"ForAllValues:StringEquals": {"dynamodb:LeadingKeys": ["ROUTE#payment"]}}))
        env["ACTUATOR"] = actuator.function_name
    worker = _image(stack, "Worker", "festiveops.runtime.scheduled",
        env | dict(MODE=mode, QUEUE_URL=queue.ref, ACCOUNT=account, ALARMS=json.dumps(alarms),
                   MODEL_SECRET=config["secret"]), directory, 55)
    _reads(worker)
    if mode == "execute":
        actuator.grant_invoke(worker)
    _grant(worker, "dynamodb:PutItem dynamodb:UpdateItem dynamodb:Query", table.attr_arn)
    _grant(worker, "dynamodb:Query", table.attr_arn + "/index/Due")
    _grant(worker, "sqs:ReceiveMessage sqs:DeleteMessage", queue.attr_arn)
    _grant(worker, "secretsmanager:GetSecretValue", config["secret"])
    events.Rule(stack, "Tick", schedule=events.Schedule.rate(Duration.minutes(1)),
                targets=[targets.LambdaFunction(worker, retry_attempts=0)])
    operator = _image(stack, "Operator", "festiveops.api.handler.lambda_handler",
                      dict(INCIDENTS_TABLE=table.ref), directory, 10)
    if mode == "execute":
        operator.add_environment("APPROVAL_TABLE", receipts.ref)
        operator.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:PutItem"], resources=[receipts.attr_arn],
            conditions={"ForAllValues:StringLike": {"dynamodb:LeadingKeys": ["APPROVAL#*"]}}))
    _grant(operator, "dynamodb:GetItem dynamodb:Query dynamodb:UpdateItem", table.attr_arn)
    reset = iam.CfnManagedPolicy(stack, "ResetRoute", policy_document=dict(Version="2012-10-17",
        Statement=[dict(Effect="Allow", Action=["dynamodb:GetItem", "dynamodb:UpdateItem"], Resource=route,
            Condition={"ForAllValues:StringEquals": {"dynamodb:LeadingKeys": ["ROUTE#payment"]}})]))
    CfnOutput(stack, "ResetRoutePolicyArn", value=reset.ref)
    http = api.CfnApi(stack, "OperatorApi", name="FestiveOps-Operator", protocol_type="HTTP")
    integration = api.CfnIntegration(stack, "OperatorIntegration", api_id=http.ref,
        integration_type="AWS_PROXY", integration_uri=operator.function_arn, payload_format_version="2.0")
    for i, path in enumerate(("GET /v1/incidents/{id}", "GET /v1/incidents/{id}/events",
                              "POST /v1/incidents/{id}/approval", "POST /v1/incidents/{id}/stop")):
        api.CfnRoute(stack, f"Route{i}", api_id=http.ref, route_key=path, authorization_type="AWS_IAM",
                     target="integrations/" + integration.ref)
    api.CfnStage(stack, "OperatorStage", api_id=http.ref, stage_name="$default", auto_deploy=True)
    operator.add_permission("Gateway", principal=iam.ServicePrincipal("apigateway.amazonaws.com"),
        source_arn=f"arn:aws:execute-api:ap-south-1:{account}:{http.ref}/*/*/v1/incidents/*")
    endpoint = f"arn:aws:execute-api:ap-south-1:{account}:{http.ref}/$default/"
    for name, paths in (("Read", ["GET/v1/incidents/*"]), ("Approve", ["POST/v1/incidents/*/approval"]),
                        ("Stop", ["POST/v1/incidents/*/stop"])):
        policy = iam.CfnManagedPolicy(stack, name + "Access", policy_document=dict(Version="2012-10-17",
            Statement=[dict(Effect="Allow", Action="execute-api:Invoke", Resource=[endpoint + p for p in paths])]))
        CfnOutput(stack, name + "PolicyArn", value=policy.ref)
    CfnOutput(stack, "Endpoint", value=http.attr_api_endpoint)


def build(config, outdir):
    """Stage only locked dependencies and runtime sources, excluding local environment files."""
    account = config["account"]
    alarms = [f"arn:aws:cloudwatch:ap-south-1:{account}:alarm:" + config["outputs"][k + "AlarmName"]
              for k in ("Errors", "CPU", "Latency")]
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for name in ("uv.lock", "pyproject.toml"):
            shutil.copy(name, root)
        shutil.copytree("src/festiveops", root / "festiveops", ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".env*"))
        (root / "Dockerfile").write_text("""FROM public.ecr.aws/lambda/python:3.12
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-dev --no-emit-project > /tmp/requirements.txt && uv pip install --target . -r /tmp/requirements.txt
COPY festiveops ./festiveops
""")
        synthesize(outdir, account, alarms, control=(config, temp))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    build(json.loads(args.config.read_text()), Path("build/control"))
