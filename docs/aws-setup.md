<!-- Operator | Phase 1 | Establish budget and deployment prerequisites -->
# AWS setup for FestiveOps

## Required now

Local tests, template synthesis and the direct model check do not require AWS credentials. For the cloud gate, the default profile already passed STS identity verification in ap-south-1. Confirm this is a disposable lab account and the intended Region. Keep account IDs and credentials private.

1. In Billing and Cost Management review applicable credits, expiry and regional costs. Decide the maximum lab spend, alert recipient and cleanup time. Check separate model-provider credits too.
2. Review AWS Budgets in the console. The CLI principal was denied DescribeBudgets. A billing administrator can confirm the budget and alerts directly or allow [budgets:ViewBudget](https://docs.aws.amazon.com/service-authorization/latest/reference/list_budgets.html) for the intended scope. No budget modification permission is needed to inspect it. Budget notifications do not enforce a spending cap.
3. After permission changes, verify the selected identity privately and repeat the read-only check.

```sh
aws configure get region
aws sts get-caller-identity
aws budgets describe-budgets --account-id "$(aws sts get-caller-identity --query Account --output text)" --query 'length(Budgets)'
```

A positive count alone cannot confirm coverage. Check scope, thresholds and subscriber delivery. Record the outcome without sharing account details.

## Before later deployment

- Use a dedicated deployment role and temporary credentials. Have the account administrator review [CDK bootstrapping](https://docs.aws.amazon.com/cdk/v2/guide/ref-cli-cmd-bootstrap.html) for that account and Region. Reuse an approved bootstrap environment where available. Bootstrap creates resources and must be reviewed separately. No administrator access or access keys need to be sent to the project team.
- Review synthesized CloudFormation changes, scoped role creation and role passing, required quotas, tags, owner and expiry. Current templates only define retained S3 reports and ECR images. No deployment command is provided at this gate.
- Plan two Availability Zones, an internal ALB, ECS Fargate capacity, Service Connect and HTTPS egress to AWS and the selected provider. Estimate networking, load balancer, compute, logging, storage and secret costs. No inbound public model endpoint is required.
- Later stacks will need CloudWatch and EventBridge for detection, SQS for delivery, DynamoDB for state, Lambda for controlled changes, API Gateway for IAM-authorized operations and Secrets Manager for the selected key. Scope secret reads to the worker. These services are planned. External model APIs do not require Bedrock.
- Before teardown export evidence, inventory retained storage and logs, and remove only owned resources. Never remove a shared bootstrap stack.
