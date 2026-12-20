"""Lab operator | Restrict manual experiments to a tagged, disposable sale stack."""

import argparse
import os
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3

from aws_cdk import Environment

from .sale import digest, settings, synthesize
from .spending import check_spending

FAULTS = ("surge", "payment-down", "slow-payment")


def lookup_zones(session, account):
    """Use the bootstrap lookup role for read-only discovery in the verified account."""
    region = session.region_name
    if region != "ap-south-1":
        raise ValueError("The sale lab is configured for Mumbai only")
    role = f"arn:aws:iam::{account}:role/cdk-hnb659fds-lookup-role-{account}-{region}"
    credentials = session.client("sts").assume_role(
        RoleArn=role, RoleSessionName="FestiveOpsZoneLookup", DurationSeconds=900)["Credentials"]
    ec2 = session.client("ec2", aws_access_key_id=credentials["AccessKeyId"],
                         aws_secret_access_key=credentials["SecretAccessKey"],
                         aws_session_token=credentials["SessionToken"])
    response = ec2.describe_availability_zones()
    zones = sorted({z["ZoneName"] for z in response["AvailabilityZones"]
                    if z["State"] == "available" and z["ZoneType"] == "availability-zone"
                    and z["RegionName"] == region and re.fullmatch(r"ap-south-1[a-z]", z["ZoneName"])})
    if len(zones) < 2:
        raise ValueError("Fewer than two available Mumbai Availability Zones")
    return tuple(zones[:2])


def authorize(env, stack, now):
    """Require explicit account, region, owner and lab opt-in before network operations."""
    if (env.get("LAB_CONFIRM") != stack or not env.get("LAB_OWNER")
            or not env.get("LAB_ACCOUNT") or not env.get("LAB_REGION")):
        raise ValueError("Set LAB_CONFIRM to the configured stack and specify LAB_ACCOUNT, LAB_REGION and LAB_OWNER")
    if env.get("LAB_ACTION") == "lab-up":
        expiry = datetime.fromisoformat(env["LAB_EXPIRES"])
        if expiry.utcoffset() is None or not now < expiry <= now + timedelta(hours=4):
            raise ValueError("Specify a timezone-aware expiry within four hours")
        if env.get("LAB_BUDGET_REVIEWED") != "yes":
            raise ValueError("Review budget, coverage and cleanup before deployment")


def outputs(stack, owner):
    """Read approved stack outputs, rejecting foreign or incomplete deployments."""
    tags = {tag["Key"]: tag["Value"] for tag in stack.get("Tags", [])}
    if tags.get("Owner") != owner or tags.get("Purpose") != "synthetic-sale-lab":
        raise ValueError("unexpected lab ownership")
    if stack["StackStatus"] not in {"CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"}:
        raise ValueError("stack is not stable")
    return {item["OutputKey"]: item["OutputValue"] for item in stack["Outputs"]}


def verify_services(ecs, cluster, services, definition, count):
    """Reject rolled-back experiments and unexpected running or desired counts."""
    result = ecs.describe_services(cluster=cluster, services=services)
    actual = {item["serviceName"]: item for item in result["services"]}
    if set(actual) != set(services):
        raise ValueError("missing lab service")
    for index, name in enumerate(services):
        item = actual[name]
        expected = count if index == 0 else 1
        if (item["desiredCount"] != expected or item["runningCount"] != expected
                or (index == 0 and item["taskDefinition"] != definition)):
            raise ValueError("unexpected service state, inspect rollback and reset")


def reset_route(client, table):
    """Restore the disposable lab only, rejecting drift after the consistent read."""
    if not table.startswith("FestiveOps-Sale-Routing"):
        raise ValueError("Unexpected route table")
    key = {"pk": {"S": "ROUTE#payment"}, "sk": {"S": "CURRENT"}}
    row = client.get_item(TableName=table, Key=key, ConsistentRead=True).get("Item")
    if not row or row["upstream"]["S"] == "primary":
        return
    version = int(row["generation"]["N"])
    client.update_item(TableName=table, Key=key,
        ConditionExpression="#g = :old AND upstream = :standby",
        UpdateExpression="SET #g = :next, upstream = :primary",
        ExpressionAttributeNames={"#g": "generation"},
        ExpressionAttributeValues={":old": {"N": str(version)}, ":next": {"N": str(version + 1)},
                                   ":primary": {"S": "primary"}, ":standby": {"S": "standby"}})


def reset_services(ecs, cluster, services, normal, slow):
    """Change only drifted settings. Scaling alone must not pass new task roles."""
    primary, checkout, standby = services
    response = ecs.describe_services(cluster=cluster, services=services)
    actual = {item["serviceName"]: item for item in response["services"]}
    if response.get("failures") or set(actual) != set(services):
        raise ValueError("missing lab service")
    if actual[primary]["taskDefinition"] not in (normal, slow):
        raise ValueError("unexpected payment revision")
    if actual[standby]["desiredCount"] != 1:
        raise ValueError("unexpected standby capacity")
    for name in (primary, checkout):
        change = {}
        if actual[name]["desiredCount"] != 1:
            change["desiredCount"] = 1
        if name == primary and actual[name]["taskDefinition"] != normal:
            change["taskDefinition"] = normal
        if change:
            ecs.update_service(cluster=cluster, service=name, **change)


def operate(action, case, env):
    """Deploy, reset or start one synthetic run. AWS errors propagate without fallback.

    Single operator only. Wait for the previous driver to exit before a new
    experiment. Do not retry an uncertain deployment or launch without inspection.
    """
    cfg = settings()
    now = datetime.now(UTC)
    authorize(dict(env, LAB_ACTION=action), cfg.stack, now)
    session = boto3.Session(region_name=env["LAB_REGION"])
    if session.client("sts").get_caller_identity()["Account"] != env["LAB_ACCOUNT"]:
        raise ValueError("unexpected AWS account")
    if action in {"lab-up", "baseline", "inject"}:
        check_spending(session, env["LAB_ACCOUNT"], now)
    cf = session.client("cloudformation")
    if action == "lab-up":
        # An existing stack must never be adopted by this one-off deployment.
        try:
            cf.describe_stacks(StackName=cfg.stack)
        except cf.exceptions.ClientError as error:
            detail = error.response["Error"]
            if detail["Code"] != "ValidationError" or "does not exist" not in detail["Message"]:
                raise
        else:
            raise ValueError("stack already exists")
        assembly = Path("cdk.sale.out")
        synthesize(cfg, assembly, env["LAB_OWNER"], env["LAB_EXPIRES"],
                   Environment(account=env["LAB_ACCOUNT"], region=session.region_name),
                   zones=lookup_zones(session, env["LAB_ACCOUNT"]))
        local_cli = Path(".venv/cdk-cli/node_modules/.bin/cdk")
        cli = str(local_cli) if local_cli.is_file() else "cdk"
        print("Automatic sale stack deletion starts at or shortly after", env["LAB_EXPIRES"], flush=True)
        subprocess.run([cli, "deploy", "--app", str(assembly), cfg.stack, "--require-approval", "any-change"],
                       env=dict(env, AWS_REGION=session.region_name, AWS_DEFAULT_REGION=session.region_name),
                       check=True)
        return

    stack, = cf.describe_stacks(StackName=cfg.stack)["Stacks"]
    out = outputs(stack, env["LAB_OWNER"])
    cluster = out["ClusterName"]
    ecs = session.client("ecs")
    if ecs.list_tasks(cluster=cluster, startedBy="festiveops-lab")["taskArns"]:
        raise ValueError("driver still active")
    if action == "lab-down":
        if env.get("LAB_DELETE") != stack["StackId"]:
            raise ValueError("confirm the full stack ID in LAB_DELETE after exporting evidence")
        cf.delete_stack(StackName=stack["StackId"])
        cf.get_waiter("stack_delete_complete").wait(StackName=stack["StackId"])
        return
    primary = out["PrimaryService"]
    services = [primary, out["CheckoutService"], out["StandbyService"]]
    waiter = ecs.get_waiter("services_stable")
    if action == "demo-reset":
        if "RoutingTable" in out:
            reset_route(session.client("dynamodb"), out["RoutingTable"])
        reset_services(ecs, cluster, services, out["NormalTask"], out["SlowTask"])
        waiter.wait(cluster=cluster, services=services)
        verify_services(ecs, cluster, services, out["NormalTask"], 1)
        return
    if action not in {"inject", "baseline"} or (action == "inject" and case not in FAULTS):
        raise ValueError("invalid experiment")
    if out["ProfileDigest"] != digest(cfg):
        raise ValueError("local profile differs from the deployed lab")
    expiry = next(tag["Value"] for tag in stack["Tags"] if tag["Key"] == "Expires")
    # Leave time for driver startup, final metrics and stopped-task cleanup.
    seconds = 1200 if action == "inject" and env.get("LAB_EXTENDED_TRIAL") == "yes" else cfg.run_seconds
    needed = timedelta(seconds=seconds, minutes=5)
    if datetime.now(UTC) + needed >= datetime.fromisoformat(expiry):
        raise ValueError("insufficient experiment time before cleanup")
    waiter.wait(cluster=cluster, services=services)
    verify_services(ecs, cluster, services, out["NormalTask"], 1)
    targets = session.client("elbv2").describe_target_health(TargetGroupArn=out["Targets"])
    if [t["TargetHealth"]["State"] for t in targets["TargetHealthDescriptions"]] != ["healthy"]:
        raise ValueError("expected one healthy checkout target")
    users = cfg.baseline_users
    if action == "inject":
        if case == "surge":
            users = int(env.get("LAB_SURGE_USERS", cfg.surge_users))
            if not cfg.baseline_users < users <= cfg.surge_users:
                raise ValueError("Surge must exceed baseline and stay within the deployed limit")
            print("Synthetic surge users", users, flush=True)
        else:
            change = {"desiredCount": 0} if case == "payment-down" else {"taskDefinition": out["SlowTask"]}
            ecs.update_service(cluster=cluster, service=primary, **change)
            waiter.wait(cluster=cluster, services=[primary])
            verify_services(ecs, cluster, services, change.get("taskDefinition", out["NormalTask"]),
                            change.get("desiredCount", 1))
    if datetime.now(UTC) + needed >= datetime.fromisoformat(expiry):
        raise ValueError("lab expiry too close, reset before cleanup")
    result = ecs.run_task(cluster=cluster, taskDefinition=out["DriverTaskArn"], launchType="FARGATE",
        startedBy="festiveops-lab", networkConfiguration={"awsvpcConfiguration": {
            "subnets": out["Subnets"].split(","), "securityGroups": [out["DriverGroup"]],
            "assignPublicIp": "ENABLED"}}, overrides={"containerOverrides": [
                {"name": "Driver", "environment": [{"name": "USERS", "value": str(users)},
                 {"name": "RUN_SECONDS", "value": str(seconds)},
                 {"name": "REQUIRE_HEALTHY", "value": str(action == "baseline").lower()}]}]})
    if result["failures"] or len(result["tasks"]) != 1:
        raise RuntimeError("driver launch failed, inspect the service and reset before retry")
    arn = result["tasks"][0]["taskArn"]
    print("Driver started", arn, flush=True)
    ecs.get_waiter("tasks_stopped").wait(cluster=cluster, tasks=[arn],
        WaiterConfig={"Delay": 10, "MaxAttempts": seconds // 10 + 60})
    task, = ecs.describe_tasks(cluster=cluster, tasks=[arn])["tasks"]
    if not any(c["name"] == "Driver" and c.get("exitCode") == 0 for c in task["containers"]):
        raise RuntimeError("driver failed, inspect its logs")
    print("Review complete minutes in", out["MetricNamespace"], "and", out["LogGroupName"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["lab-up", "lab-down", "demo-reset", "baseline", "inject"])
    operate(parser.parse_args().action, os.getenv("CASE"), os.environ)
