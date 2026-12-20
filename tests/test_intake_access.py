"""Validate the separation between admin-owned identity resources and the disposable stack."""

import json
from pathlib import Path

import pytest

from infra.control import build
from infra.intake_access import STACK, setup, workload


def test_access():
    """Keep secret and actuator grants on separate roles."""
    account = "123456789012"
    secret = (
        f"arn:aws:secretsmanager:ap-south-1:{account}:secret:FestiveOps/Groq-abc123"
    )
    roles = setup(account, "Sagar", secret)["Resources"]
    deploy = json.dumps(roles["Deploy"])
    assert ":user/Sagar" in deploy and "cloudformation:RoleArn" in deploy
    assert "stack/FestiveOps-Intake/*" in deploy and "UpdateService" not in deploy
    assert "iam:CreateRole" not in json.dumps(
        roles
    ) and "iam:PutRolePolicy" not in json.dumps(roles)
    assert [k for k, v in roles.items() if secret in json.dumps(v)] == ["Worker"]
    assert [k for k, v in roles.items() if "ecs:UpdateService" in json.dumps(v)] == [
        "Actuator"
    ]
    assert "FestiveOps-Sale-Cluster*/FestiveOps-Sale-CheckoutService*" in json.dumps(
        roles["Actuator"]
    )


@pytest.mark.parametrize("mode", ["observe", "dry_run", "execute"])
def test_workload(mode, tmp_path):
    """Check the role bindings and low-quota execution guard."""
    config = json.loads(Path("docs/control-fixture.json").read_text())
    config.update(mode=mode, authorize="FestiveOps-Sale")
    build(config, tmp_path)
    original = json.loads((tmp_path / f"{STACK}.template.json").read_text())
    if mode == "execute":
        with pytest.raises(ValueError, match="concurrent"):
            workload(original, config["account"], mode, 1)
        small = workload(original, config["account"], mode, 10)
        assert "ReservedConcurrentExecutions" not in json.dumps(small)
        assert "FestiveOps-Intake-Actuator" in json.dumps(small)
    result = workload(
        original, config["account"], mode, 103 if mode == "execute" else 10
    )
    raw = json.dumps(result)
    assert "AWS::IAM::" not in raw and "OperatorApi" not in raw
    assert "Fn::ImportValue" in raw and "AWS_IAM" in raw
    functions = [
        v["Properties"]
        for v in result["Resources"].values()
        if v["Type"] == "AWS::Lambda::Function"
    ]
    assert len(functions) == (3 if mode == "execute" else 2)
    for f in functions:
        assert f["Role"].endswith("/" + f["FunctionName"])
        assert ("ReservedConcurrentExecutions" in f) == (mode == "execute")


def test_desktop_publish(tmp_path, monkeypatch):
    """Use the active Desktop socket even with an isolated Docker credential directory."""
    import base64
    from unittest.mock import Mock

    from infra import intake_deploy as deploy

    manifest = {"dockerImages": {"tag": {"source": {"directory": "asset"}}}}
    (tmp_path / f"{STACK}.assets.json").write_text(json.dumps(manifest))
    publisher = Mock()
    ecr = publisher.client.return_value
    ecr.exceptions.ImageNotFoundException = KeyError
    ecr.describe_images.side_effect = KeyError
    ecr.get_authorization_token.return_value = {
        "authorizationData": [{"authorizationToken": base64.b64encode(b"AWS:sample")}]
    }
    monkeypatch.setattr(deploy, "assume", lambda *_: publisher)
    docker = Mock()
    docker.check_output.return_value = "unix:///desktop/docker.sock\n"
    monkeypatch.setattr(deploy, "subprocess", docker)
    deploy.publish(None, "123456789012", tmp_path)
    build_image, login, push = docker.run.call_args_list
    assert "--platform" in build_image.args[0]
    assert login.kwargs["input"] == b"sample"
    for call in (login, push):
        assert call.args[0][3:5] == ["--host", "unix:///desktop/docker.sock"]
        assert "sample" not in str(call.args)
