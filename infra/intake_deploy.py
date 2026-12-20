"""Deploy the scoped intake template directly with CloudFormation and the CDK image publisher."""

import argparse
import base64
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import boto3
from botocore.exceptions import ClientError

from .control import build
from .intake_access import ACCESS, DEPLOY, EXEC, REGION, STACK, repo, setup, workload
from .operator import outputs
from .spending import check_spending


def assume(session, account, role):
    """Open a short-lived session without writing credentials."""
    credentials = session.client("sts").assume_role(
        RoleArn=f"arn:aws:iam::{account}:role/{role}",
        RoleSessionName="FestiveOpsIntake",
    )["Credentials"]
    return boto3.Session(
        region_name=REGION,
        aws_access_key_id=credentials["AccessKeyId"],
        aws_secret_access_key=credentials["SecretAccessKey"],
        aws_session_token=credentials["SessionToken"],
    )


def publish(session, account, folder):
    """Build and upload the image under the CDK asset hash if absent."""
    manifest = json.loads((folder / f"{STACK}.assets.json").read_text())
    ((tag, asset),) = manifest["dockerImages"].items()
    publisher = assume(
        session, account, f"cdk-hnb659fds-image-publishing-role-{account}-{REGION}"
    )
    ecr = publisher.client("ecr")
    registry = f"{account}.dkr.ecr.{REGION}.amazonaws.com"
    image = f"{registry}/{repo(account)}:{tag}"
    try:
        ecr.describe_images(repositoryName=repo(account), imageIds=[{"imageTag": tag}])
        return
    except ecr.exceptions.ImageNotFoundException:
        pass
    subprocess.run(
        [
            "docker",
            "build",
            "--platform",
            "linux/amd64",
            "--provenance=false",
            "-t",
            image,
            str(folder / asset["source"]["directory"]),
        ],
        check=True,
    )
    auth = ecr.get_authorization_token()["authorizationData"][0]
    password = base64.b64decode(auth["authorizationToken"]).split(b":", 1)[1]
    with TemporaryDirectory() as directory:
        # A temporary Docker config does not inherit the active Desktop context.
        host = subprocess.check_output(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            text=True,
        ).strip()
        docker = ["docker", "--config", directory, "--host", host]
        subprocess.run(
            docker + ["login", "--username", "AWS", "--password-stdin", registry],
            input=password,
            check=True,
        )
        subprocess.run(docker + ["push", image], check=True)


def main():
    """Run one explicit lifecycle action for the selected sandbox."""
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "action", choices=["setup", "check", "observe", "dry_run", "execute", "delete"]
    )
    cli.add_argument("--account", required=True)
    cli.add_argument("--confirm")
    args = cli.parse_args()
    session = boto3.Session(region_name=REGION)
    account = args.account
    identity = session.client("sts").get_caller_identity()
    if identity["Arn"] != f"arn:aws:iam::{account}:user/Sagar":
        raise ValueError("Unexpected account or operator")
    folder = Path("build/aws-console")
    folder.mkdir(parents=True, exist_ok=True)
    if args.action == "setup":
        secret = session.client("secretsmanager").describe_secret(
            SecretId="FestiveOps/Groq"
        )["ARN"]
        (folder / f"{ACCESS}.json").write_text(
            json.dumps(setup(account, "Sagar", secret), indent=2)
        )
        return
    cf = assume(session, account, DEPLOY).client("cloudformation")
    service = f"arn:aws:iam::{account}:role/{EXEC}"
    try:
        old = cf.describe_stacks(StackName=STACK)["Stacks"][0]
    except ClientError as error:
        info = error.response["Error"]
        if info["Code"] != "ValidationError" or "does not exist" not in info["Message"]:
            raise
        old = None
    if args.action == "check":
        print(old["StackId"] if old else "Deployment role available, intake absent")
        return
    if old and (
        old.get("RoleARN") != service
        or not any(o["OutputKey"] == "LabOwner" and o["OutputValue"] == "Sagar"
                   for o in old.get("Outputs", []))
    ):
        raise ValueError("Unexpected stack owner or service role")
    if args.action == "delete":
        if not old or args.confirm != old["StackId"]:
            raise ValueError("Confirm exact intake stack ID")
        cf.delete_stack(StackName=old["StackId"], RoleARN=service)
        cf.get_waiter("stack_delete_complete").wait(StackName=old["StackId"])
        return
    if args.action == "execute" and args.confirm != "FestiveOps-Sale":
        raise ValueError("Explicit execution confirmation required")
    now = datetime.now(UTC)
    check_spending(session, account, now)
    sale = session.client("cloudformation").describe_stacks(
        StackName="FestiveOps-Sale"
    )["Stacks"][0]
    out = outputs(sale, "Sagar")
    expires = datetime.fromisoformat(
        next(t["Value"] for t in sale["Tags"] if t["Key"] == "Expires")
    )
    if (expires - now).total_seconds() < 900:
        raise ValueError("Insufficient time before sale expiry")
    secret = session.client("secretsmanager").describe_secret(
        SecretId="FestiveOps/Groq"
    )["ARN"]
    quota = session.client("lambda").get_account_settings()["AccountLimit"][
        "UnreservedConcurrentExecutions"
    ]
    config = {
        "account": account,
        "secret": secret,
        "mode": args.action,
        "outputs": out,
        "expires": int(expires.timestamp()),
        "authorize": args.confirm,
    }
    with TemporaryDirectory() as temp:
        root = Path(temp)
        build(config, root)
        template = workload(
            json.loads((root / f"{STACK}.template.json").read_text()),
            account,
            args.action,
            quota,
        )
        # Stack tags propagate to API Gateway stages and require additional IAM rights.
        template["Outputs"]["LabOwner"] = {"Value": "Sagar"}
        body = json.dumps(template, indent=2)
        (folder / f"{STACK}.json").write_text(body)
        if old:
            print(
                "Current resources:",
                list(cf.get_template(StackName=STACK)["TemplateBody"]["Resources"]),
            )
        print("Proposed resources:", list(template["Resources"]), flush=True)
        publish(session, account, root)
    params = {
        "StackName": old["StackId"] if old else STACK,
        "RoleARN": service,
        "TemplateBody": body,
    }
    operation = "update" if old else "create"
    result = getattr(cf, operation + "_stack")(**params)
    print(result["StackId"], flush=True)
    cf.get_waiter("stack_" + operation + "_complete").wait(StackName=result["StackId"])


if __name__ == "__main__":
    main()
