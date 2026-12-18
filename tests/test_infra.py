"""Lab engineering | Review the synthesized Phase 1 storage and access boundaries."""

import json
from pathlib import Path

import pytest

from infra.app import synthesize


def test_foundations(tmp_path: Path) -> None:
    """Synthesize to a private temporary path and fail on unexpected resources or grants."""
    synthesize(
        {"FESTIVEOPS_STACK_PREFIX": "Trial", "FESTIVEOPS_REPORT_DAYS": "4"},
        tmp_path,
    )
    templates = list(tmp_path.glob("*.template.json"))
    assert {p.name for p in templates} == {
        "Trial-Control.template.json",
        "Trial-Workload.template.json",
    }
    resources = [
        item
        for path in templates
        for item in json.loads(path.read_text())["Resources"].values()
        if item["Type"] != "AWS::CDK::Metadata"
    ]
    by_type = {item["Type"]: item for item in resources}
    assert len(resources) == 3
    bucket = by_type["AWS::S3::Bucket"]
    assert bucket["DeletionPolicy"] == "Retain"
    props = bucket["Properties"]
    assert "BucketName" not in props
    assert props["PublicAccessBlockConfiguration"] == {
        "BlockPublicAcls": True,
        "IgnorePublicAcls": True,
        "BlockPublicPolicy": True,
        "RestrictPublicBuckets": True,
    }
    assert "BucketEncryption" in props
    (rule,) = props["LifecycleConfiguration"]["Rules"]
    assert rule["ExpirationInDays"] == 4 and rule["Status"] == "Enabled"
    policy = by_type["AWS::S3::BucketPolicy"]["Properties"]["PolicyDocument"]
    (statement,) = policy["Statement"]
    assert statement["Effect"] == "Deny"
    secure = statement["Condition"]["Bool"]["aws:SecureTransport"]
    assert str(secure).lower() == "false"
    repo = by_type["AWS::ECR::Repository"]
    assert repo["DeletionPolicy"] == "Retain"
    props = repo["Properties"]
    assert "RepositoryName" not in props
    assert "RepositoryPolicyText" not in props
    assert props["ImageTagMutability"] == "IMMUTABLE"
    assert props["ImageScanningConfiguration"]["ScanOnPush"] is True


@pytest.mark.parametrize(
    "settings",
    [
        {"FESTIVEOPS_STACK_PREFIX": "../escape"},
        {"FESTIVEOPS_STACK_PREFIX": "A" * 120},
        {"FESTIVEOPS_REPORT_DAYS": "0"},
        {"FESTIVEOPS_REPORT_DAYS": "366"},
        {"FESTIVEOPS_REPORT_DAYS": "forever"},
    ],
)
def test_invalid_settings(settings: dict[str, str], tmp_path: Path) -> None:
    """Require malformed names and report lifetimes to fail before filesystem output."""
    with pytest.raises(ValueError):
        synthesize(settings, tmp_path)
    assert not list(tmp_path.iterdir())
