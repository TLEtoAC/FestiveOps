"""Lab operator | Check reported AWS costs before adding sale traffic or infrastructure."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

PROJECT = "FestiveOps-Credits20"
MONTHLY = "FestiveOps-NetCharges"
ALERTS = {PROJECT: (1, 5, 10, 15, 19), MONTHLY: (0.01,)}
LIMIT = Decimal("20")
RESERVE = Decimal("5")


def _spend(client, account, name, now):
    key = dict(AccountId=account, BudgetName=name)
    budget = client.describe_budget(**key)["Budget"]
    net = name == MONTHLY
    period = budget["TimePeriod"]
    types = budget.get("CostTypes", {})
    if (budget["BudgetType"] != "COST" or budget["TimeUnit"] != ("MONTHLY" if net else "CUSTOM")
            or budget.get("CostFilters") or budget.get("FilterExpression") or budget.get("BillingViewArn")
            or budget.get("HealthStatus", {}).get("Status") == "UNHEALTHY"
            or types.get("IncludeCredit") is not net or types.get("IncludeRefund") is not False
            or not period["Start"] <= now < period["End"]
            or (not net and period["Start"] > datetime(2026, 12, 19, tzinfo=UTC))):
        raise ValueError(f"Check scope, dates and health of {name}")
    notes = client.describe_notifications_for_budget(**key).get("Notifications", [])
    required = set(ALERTS[name])
    for note in notes:
        if (note["NotificationType"] != "ACTUAL" or note["ComparisonOperator"] != "GREATER_THAN"
                or note.get("ThresholdType") != "ABSOLUTE_VALUE" or note["Threshold"] not in required):
            continue
        fields = {k: note[k] for k in ("NotificationType", "ComparisonOperator", "ThresholdType", "Threshold")}
        subscribers = client.describe_subscribers_for_notification(**key, Notification=fields)
        if any(s["SubscriptionType"] == "EMAIL" for s in subscribers.get("Subscribers", [])):
            required.remove(note["Threshold"])
    if required:
        raise ValueError(f"Missing email alerts for {name}")
    actual = budget.get("CalculatedSpend", {}).get("ActualSpend", {})
    if actual.get("Unit") != "USD":
        raise ValueError(f"No USD spend data yet for {name}")
    return Decimal(actual["Amount"])


def check_spending(session, account, now):
    """Reserve a run's headroom and block new work on missing data or uncovered charges."""
    budgets = session.client("budgets", region_name="us-east-1")
    spent = _spend(budgets, account, PROJECT, now)
    net = _spend(budgets, account, MONTHLY, now)
    if net > 0 or not 0 <= spent < LIMIT - RESERVE:
        raise ValueError("Reported cost reached the safety margin or shows net charges")
    billing = session.client("billing", region_name="us-east-1")
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    credits = billing.get_credits(accountId=account, startDate=month).get("credits", [])
    available = sum(Decimal(c["remainingAmount"]["currencyAmount"]) for c in credits
                    if c["creditStatus"] == "ENABLED" and c["endDate"] > now + timedelta(hours=4)
                    and c["remainingAmount"]["currencyCode"] == "USD")
    if available < LIMIT - spent:
        raise ValueError("Insufficient verified USD credits for the remaining allowance")
    return spent, net, available
