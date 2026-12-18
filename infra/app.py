"""Lab engineering | Build isolated control and workload templates for review."""

import os
import re
from collections.abc import Mapping
from pathlib import Path

from aws_cdk import App, CfnOutput, Duration, RemovalPolicy, Stack
from aws_cdk import aws_ecr as ecr
from aws_cdk import aws_s3 as s3


def synthesize(settings: Mapping[str, str], outdir: Path) -> None:
    """Write a CDK assembly to outdir without AWS lookups or deployment.

    Read the stack prefix and report lifetime in days from settings. Reject
    invalid configuration with ValueError before writing. Use a separate
    output directory for each concurrent synthesis. CDK errors propagate.
    """
    prefix = settings.get("FESTIVEOPS_STACK_PREFIX", "FestiveOps")
    # Reserve space for the longest suffix in a 128-character stack name.
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,118}", prefix):
        raise ValueError("Invalid FESTIVEOPS_STACK_PREFIX")
    days = settings.get("FESTIVEOPS_REPORT_DAYS", "7")
    if not re.fullmatch(r"[0-9]{1,3}", days) or not 1 <= int(days) <= 365:
        raise ValueError("FESTIVEOPS_REPORT_DAYS must be 1 to 365")

    app = App(outdir=str(outdir), auto_synth=False)
    control = Stack(app, f"{prefix}-Control")
    workload = Stack(app, f"{prefix}-Workload")

    # Generate physical names so separate labs cannot share report or image data.
    reports = s3.Bucket(
        control,
        "Reports",
        block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
        encryption=s3.BucketEncryption.S3_MANAGED,
        enforce_ssl=True,
        lifecycle_rules=[s3.LifecycleRule(expiration=Duration.days(int(days)))],
        removal_policy=RemovalPolicy.RETAIN,
    )
    CfnOutput(control, "ReportBucket", value=reports.bucket_name)

    images = ecr.Repository(
        workload,
        "Images",
        image_tag_mutability=ecr.TagMutability.IMMUTABLE,
        image_scan_on_push=True,
        encryption=ecr.RepositoryEncryption.AES_256,
        removal_policy=RemovalPolicy.RETAIN,
    )
    CfnOutput(workload, "ImageRepository", value=images.repository_uri)
    app.synth()


if __name__ == "__main__":
    synthesize(os.environ, Path("cdk.out"))
