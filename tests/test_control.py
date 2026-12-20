"""Offline synthesis and publisher-to-observer contract checks."""

import json
from pathlib import Path
from datetime import UTC, datetime

import pytest

from festiveops.adapters.aws_observer import read_checkout_metrics
from infra.control import build
from lab.load.metrics import Window


@pytest.mark.parametrize("mode", ["execute", "observe"])
def test_control(mode, tmp_path):
    """Only the explicit execution assembly contains the mutation role."""
    config = json.loads(Path("docs/control-fixture.json").read_text())
    if mode == "execute":
        config.update(mode=mode, authorize="FestiveOps-Sale")
    build(config, tmp_path)
    raw = (tmp_path / "FestiveOps-Intake.template.json").read_text()
    resources = list(json.loads(raw)["Resources"].values())
    routes = [r["Properties"] for r in resources if r["Type"] == "AWS::ApiGatewayV2::Route"]
    assert len(routes) == 4 and all(r["AuthorizationType"] == "AWS_IAM" for r in routes)
    assert ("ecs:UpdateService" in raw) == (mode == "execute")
    assert sum(r["Type"] == "AWS::Lambda::Function" for r in resources) == (3 if mode == "execute" else 2)


def test_publisher_contract():
    """Query a real published window using exact metric names, dimensions and times."""
    rows = Window(failed=240, probe=False, dependencies={"Primary": False, "Standby": True}).data(60, "lab")

    class _Cloud:
        def get_metric_data(self, MetricDataQueries, StartTime, EndTime):
            """Resolve query selectors against the load generator's actual output."""
            data = []
            for q in MetricDataQueries:
                m = q["MetricStat"]["Metric"]
                if m["Namespace"] == "FestiveOps/lab":
                    values = [row["Value"] for row in rows if row["MetricName"] == m["MetricName"]
                              and m["Dimensions"] == row["Dimensions"] and row["Timestamp"] == StartTime]
                else:
                    values = [{"p95": .009, "cpu": 22, "memory": 55}[q["Id"]]]
                data.append(dict(Id=q["Id"], Values=values, Timestamps=[StartTime]))
            return {"MetricDataResults": data}

    f = read_checkout_metrics(_Cloud(), "FestiveOps/lab", "alb", "cluster", "svc",
                              datetime.fromtimestamp(120, UTC), dependencies=True)
    assert f["failed"] == f["attempted"] == 240 and not f["probe"] and f["p95_ms"] == 9
