"""Evaluation | Block unverified or expensive starts without trapping existing resources."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

from infra import operator
from infra.spending import ALERTS, MONTHLY, check_spending


@pytest.mark.parametrize("gross,net,credit,alerts,allowed", [
    ("14.99", "0", "25", True, True), ("15", "0", "50", True, False),
    ("0", "0.001", "25", True, False), ("0", "0", "10", True, False),
    ("0", "0", "25", False, False)])
def test_budget_gate(gross, net, credit, alerts, allowed):
    """Require a reserve, credit coverage and active notifications."""
    now = datetime(2026, 12, 20, tzinfo=UTC)
    session = Mock()
    client = session.client.return_value

    def _describe(**key):
        monthly = key["BudgetName"] == MONTHLY
        return {"Budget": dict(BudgetType="COST", TimeUnit="MONTHLY" if monthly else "CUSTOM",
            TimePeriod=dict(Start=now - timedelta(days=1), End=now + timedelta(days=30)),
            CostTypes=dict(IncludeCredit=monthly, IncludeRefund=False),
            CalculatedSpend=dict(ActualSpend=dict(Amount=net if monthly else gross, Unit="USD")))}

    client.describe_budget.side_effect = _describe
    client.describe_notifications_for_budget.side_effect = lambda **key: {"Notifications": [
        dict(NotificationType="ACTUAL", ComparisonOperator="GREATER_THAN", ThresholdType="ABSOLUTE_VALUE",
             Threshold=x) for x in ALERTS[key["BudgetName"]]]}
    client.describe_subscribers_for_notification.return_value = {
        "Subscribers": [{"SubscriptionType": "EMAIL"}] if alerts else []}
    client.get_credits.return_value = {"credits": [dict(creditStatus="ENABLED", endDate=now + timedelta(days=1),
        remainingAmount=dict(currencyCode="USD", currencyAmount=credit))]}
    if allowed:
        assert check_spending(session, "demo", now)[2] == 25
    else:
        with pytest.raises(ValueError):
            check_spending(session, "demo", now)


@pytest.mark.parametrize("action", ["lab-up", "baseline", "inject", "demo-reset", "lab-down"])
def test_gate_scope(monkeypatch, action):
    """A failed billing read stops new work while cleanup can still inspect the stack."""
    session = Mock()
    client = session.client.return_value
    client.get_caller_identity.return_value = {"Account": "demo"}
    client.describe_stacks.side_effect = RuntimeError("stack read")
    monkeypatch.setattr(operator.boto3, "Session", Mock(return_value=session))
    gate = Mock(side_effect=RuntimeError("billing read"))
    monkeypatch.setattr(operator, "check_spending", gate)
    env = dict(LAB_CONFIRM="FestiveOps-Sale", LAB_OWNER="lab", LAB_ACCOUNT="demo",
               LAB_REGION="ap-south-1", LAB_BUDGET_REVIEWED="yes",
               LAB_EXPIRES=(datetime.now(UTC) + timedelta(hours=1)).isoformat())
    cleanup = action in {"lab-down", "demo-reset"}
    with pytest.raises(RuntimeError, match="stack read" if cleanup else "billing read"):
        operator.operate(action, "surge", env)
    assert gate.called != cleanup
