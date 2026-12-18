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

## Phase 3 · Sale lab readiness · 2026-12-18

The new sale template is opt-in and separate from the Phase 1 storage templates. See [Phase 3 verification](../TESTING.md). The earlier statement about templates covering only storage describes Phase 1.

The operator reported approximately USD 108 available. Verify actual eligibility and expiration. Suggested allowance is USD 5 for the first run and USD 10–20 across short development sessions. These are planning estimates. No spend has been authorized or measured. External model fees are separate.

For a conservative four-hour compute example, six 0.5 vCPU, 1 GiB tasks cost roughly USD 0.62 at the [Mumbai Linux x86 estimate](https://instances.usage.ai/fargate?region=ap-south-1). Four public addresses for four hours add about USD 0.08 at [AWS network rates](https://aws.amazon.com/vpc/pricing/). Additional charges include [ALB time and capacity](https://aws.amazon.com/elasticloadbalancing/pricing/), images, synthetic orders, Cloud Map, [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/), data transfer and deployment overlap. Recalculate before launch. No NAT gateway is provisioned.

The deployer needs permission to assume the approved CDK bootstrap deployment and asset publishing roles. The lab operator needs STS identity, CloudFormation stack inspection, ECS list/describe/wait, ELB target health, run-task for the driver and pass-role for its exact execution and task roles. Fault and reset operations additionally need UpdateService for the lab checkout and primary only. Restrict teardown rights to the specific lab stack. No runtime task should receive operator permissions. The CDK CLI and bootstrap are deployment prerequisites, separate from the tested Python library.

The expiry tag restricts new experiments. It does not automatically delete resources. Schedule a supervised cleanup before deployment. Clean up lab-specific CDK assets separately after checking for shared use.
