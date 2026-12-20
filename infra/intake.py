"""Phase 4 | Render the Mumbai alert intake and worker policy without AWS lookups."""

import re
from pathlib import Path

from aws_cdk import App, CfnOutput, Environment, Stack
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_dynamodb as db
from aws_cdk import aws_events as events
from aws_cdk import aws_iam as iam
from aws_cdk import aws_sqs as sqs

_REGION = "ap-south-1"
_STACK = "FestiveOps-Intake"


def _policy(stack, queue, source):
    """Only EventBridge may submit messages, and only from the named rule."""
    scope = dict(Action="sqs:SendMessage", Resource=queue.attr_arn)
    return sqs.CfnQueuePolicy(stack, queue.node.id + "Policy", queues=[queue.ref],
        policy_document=dict(Version="2012-10-17", Statement=[
            dict(**scope, Effect="Allow", Principal={"Service": "events.amazonaws.com"},
                 Condition={"ArnEquals": {"aws:SourceArn": source}}),
            # An allow alone would not exclude a same-account identity with SendMessage.
            dict(**scope, Effect="Deny", Principal="*",
                 Condition={"ArnNotEquals": {"aws:SourceArn": source}}),
        ]))


def _dlq(stack, name, redrive):
    """Watch visible messages, including automatic redrive from the intake queue."""
    queue = sqs.CfnQueue(stack, name, sqs_managed_sse_enabled=True,
                         message_retention_period=14 * 86400, redrive_allow_policy=redrive)
    cw.CfnAlarm(stack, name + "Alarm", namespace="AWS/SQS",
                metric_name="ApproximateNumberOfMessagesVisible",
                dimensions=[cw.CfnAlarm.DimensionProperty(name="QueueName", value=queue.attr_queue_name)],
                period=60, statistic="Maximum", evaluation_periods=1,
                comparison_operator="GreaterThanThreshold", threshold=0,
                treat_missing_data="notBreaching")
    return queue


def synthesize(outdir: Path, account: str, alarms: list[str], *, control=None) -> None:
    """Accept three distinct, exact sale alarm ARNs. Create a local assembly only.

    Use the sale stack's current alarm outputs. Refresh the allowlist whenever that
    stack is replaced. The consumer policy is exported without granting any identity.
    """
    if not isinstance(account, str) or not re.fullmatch("[0-9]{12}", account):
        raise ValueError("Invalid AWS account")
    prefix = f"arn:aws:cloudwatch:{_REGION}:{account}:alarm:"
    if (not isinstance(alarms, list) or len(alarms) != 3 or
            not all(isinstance(a, str) and a.startswith(prefix) and
                    re.fullmatch(r"FestiveOps-Sale-[A-Za-z0-9_-]+", a[len(prefix):]) and
                    len(a[len(prefix):]) <= 255 for a in alarms) or len(set(alarms)) != 3):
        raise ValueError("Expected three distinct sale alarm ARNs from the Mumbai account")

    app = App(outdir=str(outdir), auto_synth=False)
    stack = Stack(app, _STACK, env=Environment(account=account, region=_REGION))
    # Fixed names avoid circular dependencies and allow policies to precede the rule.
    name = _STACK + "-Alerts"
    rule_arn = f"arn:aws:events:{_REGION}:{account}:rule/{name}"
    queue_arn = f"arn:aws:sqs:{_REGION}:{account}:{name}"
    delivery = _dlq(stack, "DeliveryDLQ", {"redrivePermission": "denyAll"})
    processing = _dlq(stack, "ProcessingDLQ",
                      {"redrivePermission": "byQueue", "sourceQueueArns": [queue_arn]})
    queue = sqs.CfnQueue(stack, "Alerts", queue_name=name, sqs_managed_sse_enabled=True,
                         visibility_timeout=60, receive_message_wait_time_seconds=20,
                         redrive_policy={"deadLetterTargetArn": processing.attr_arn, "maxReceiveCount": 5})
    rule = events.CfnRule(stack, "AlarmChanges", name=name, state="ENABLED",
        event_pattern={"source": ["aws.cloudwatch"], "detail-type": ["CloudWatch Alarm State Change"],
                       "account": [account], "region": [_REGION], "resources": alarms,
                       "detail": {"state": {"value": ["ALARM", "OK", "INSUFFICIENT_DATA"]}}},
        targets=[events.CfnRule.TargetProperty(id="Intake", arn=queue.attr_arn,
                 dead_letter_config=events.CfnRule.DeadLetterConfigProperty(arn=delivery.attr_arn))])
    for target in (queue, delivery):
        rule.add_resource_dependency(_policy(stack, target, rule_arn))

    def _keys(partition, sort):
        return [db.CfnTable.KeySchemaProperty(attribute_name=partition, key_type="HASH"),
                db.CfnTable.KeySchemaProperty(attribute_name=sort, key_type="RANGE")]

    table = db.CfnTable(stack, "Incidents", billing_mode="PAY_PER_REQUEST",
        attribute_definitions=[
            db.CfnTable.AttributeDefinitionProperty(attribute_name=k, attribute_type=t)
            for k, t in (("pk", "S"), ("sk", "S"), ("due_pk", "S"), ("due_at", "N"))],
        key_schema=_keys("pk", "sk"),
        global_secondary_indexes=[db.CfnTable.GlobalSecondaryIndexProperty(
            index_name="Due", projection=db.CfnTable.ProjectionProperty(projection_type="KEYS_ONLY"),
            key_schema=_keys("due_pk", "due_at"))])
    # DynamoDB authorizes the individual operations inside a transaction.
    policy = iam.CfnManagedPolicy(stack, "Consumer", policy_document=dict(Version="2012-10-17", Statement=[
        dict(Effect="Allow", Action=["sqs:ReceiveMessage", "sqs:DeleteMessage"], Resource=queue.attr_arn),
        dict(Effect="Allow", Action=["dynamodb:GetItem", "dynamodb:Query"], Resource=table.attr_arn),
        dict(Effect="Allow", Action=["dynamodb:Query"], Resource=table.attr_arn + "/index/Due"),
        dict(Effect="Allow", Action=["dynamodb:PutItem"],
             Resource=table.attr_arn,
             Condition={"StringEquals": {"dynamodb:EnclosingOperation": "TransactWriteItems"}}),
    ]))
    CfnOutput(stack, "QueueUrl", value=queue.ref)
    CfnOutput(stack, "TableName", value=table.ref)
    CfnOutput(stack, "ConsumerPolicyArn", value=policy.ref)
    if control:
        from .control import attach
        attach(stack, table, queue, alarms, account, *control)
    app.synth()
