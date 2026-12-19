<!-- Operator | Phase 1 | Establish budget and deployment prerequisites -->
# AWS setup for FestiveOps

## Phase 3 status · 2026-12-19

The original Mumbai sandbox already has CDKToolkit v34, FestiveOps-Cleanup, the managed operator policy and two budgets. The last inspection found no sale stack. Do not repeat one-time setup in that account. See the [handoff](../README.md) and [branch evidence](branches/phase-3.md). All costs, access and quotas are snapshots and must be rechecked before a new run.

## Read-only preflight

Local tests, template synthesis and the direct model check do not require AWS credentials. For the cloud gate, the default profile already passed STS identity verification in ap-south-1. Confirm this is a disposable lab account and the intended Region. Keep account IDs and credentials private.

1. In Billing and Cost Management review applicable credits, expiry and regional costs. Decide the maximum lab spend, alert recipient and cleanup time. Check separate model-provider credits too.
2. Review AWS Budgets in the console. The initial DescribeBudgets denial was resolved. For another account, verify IAM billing access and policy grants. A billing administrator can confirm the budget and alerts directly or allow [budgets:ViewBudget](https://docs.aws.amazon.com/service-authorization/latest/reference/list_budgets.html) for the intended scope. No budget modification permission is needed to inspect it. Budget notifications do not enforce a spending cap.
3. After permission changes, verify the selected identity privately and repeat the read-only check.

```sh
aws configure get region
aws sts get-caller-identity
aws budgets describe-budgets --account-id "$(aws sts get-caller-identity --query Account --output text)" --query 'length(Budgets)'
```

A positive count alone cannot confirm coverage. Check scope, thresholds and subscriber delivery. Record the outcome without sharing account details.

## Before later deployment

- Use a dedicated deployment role and temporary credentials. Have the account administrator review [CDK bootstrapping](https://docs.aws.amazon.com/cdk/v2/guide/ref-cli-cmd-bootstrap.html) for that account and Region. Reuse an approved bootstrap environment where available. Bootstrap creates resources and must be reviewed separately. No administrator access or access keys need to be sent to the project team.
- Review synthesized CloudFormation changes, scoped role creation and role passing, required quotas, tags, owner and expiry. Phase 1 templates cover retained storage. The Phase 3 lab and cleanup templates are separate.
- Plan two Availability Zones, an internal ALB, ECS Fargate capacity, Service Connect and HTTPS egress to AWS and the selected provider. Estimate networking, load balancer, compute, logging, storage and secret costs. No inbound public model endpoint is required.
- Later stacks will need CloudWatch and EventBridge for detection, SQS for delivery, DynamoDB for state, Lambda for controlled changes, API Gateway for IAM-authorized operations and Secrets Manager for the selected key. Scope secret reads to the worker. These services are planned. External model APIs do not require Bedrock.
- Before teardown export evidence, inventory retained storage and logs, and remove only owned resources. Never remove a shared bootstrap stack.

## Phase 3 · Sale lab readiness · 2026-12-18

The new sale template is opt-in and separate from the Phase 1 storage templates. See [Phase 3 verification](../TESTING.md). The earlier statement about templates covering only storage describes Phase 1.

Recheck actual eligibility and expiration. The approved ceiling below applies across sessions. External model fees are separate.

For a conservative four-hour compute example, six 0.5 vCPU, 1 GiB tasks cost roughly USD 0.62 at the [Mumbai Linux x86 estimate](https://instances.usage.ai/fargate?region=ap-south-1). Four public addresses for four hours add about USD 0.08 at [AWS network rates](https://aws.amazon.com/vpc/pricing/). Additional charges include [ALB time and capacity](https://aws.amazon.com/elasticloadbalancing/pricing/), images, synthetic orders, Cloud Map, [CloudWatch](https://aws.amazon.com/cloudwatch/pricing/), data transfer and deployment overlap. Recalculate before launch. No NAT gateway is provisioned.

The deployer needs permission to assume the approved CDK bootstrap deployment and asset publishing roles. The lab operator needs STS identity, CloudFormation stack inspection, ECS list/describe/wait, ELB target health, run-task for the driver and pass-role for its exact execution and task roles. Fault and reset operations additionally need UpdateService for the lab checkout and primary only. Restrict teardown rights to the specific lab stack. No runtime task should receive operator permissions. The CDK CLI and bootstrap are deployment prerequisites, separate from the tested Python library.

The expiry tag restricts new experiments. EventBridge Scheduler requests automatic deletion at expiry. Supervise each run and verify deletion. Clean up lab-specific CDK assets separately after checking for shared use.

## Phase 3 credit authorization and activation checks · 2026-12-18

The operator authorized up to USD 20 of eligible AWS credits total, with no authorization for out-of-pocket costs. First lab target remains below USD 5. This was the authorization before the two persistent setup stacks were created.

Run `make aws-preflight` from the selected sandbox profile. It reports results independently and never deploys. A successful exit only means the report ran. A CloudFormation ValidationError can indicate an absent stack. Verify the specific cause before deployment. AccessDeniedException requires review of the indicated permission. OptInRequired and SubscriptionRequiredException require checking service availability and account activation separately.

The initial activation failures cleared. For a recurrence check [AWS activation guidance](https://repost.aws/knowledge-center/create-and-activate-aws-account) and open CloudFormation and Systems Manager in Mumbai. If the account is already active but the subscription errors persist, contact AWS account support. Do not upgrade a plan or enable paid services solely to resolve these errors.

Use an existing authorized sandbox profile or ask the account administrator to review billing:GetCredits, budgets:ViewBudget, cloudformation:DescribeStacks, ssm:GetParameter for the bootstrap parameter, ecs:ListClusters and servicequotas:GetServiceQuota. Alternatively confirm the billing details privately in the console. Verify AWS credit eligibility and expiration against the intended lab services. Review [how credits apply](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/useconsolidatedbilling-credits.html) and budget alerts. No secrets belong in the report.

## Phase 3 spending checks · 2026-12-19

[The operator](../infra/operator.py) calls [check_spending](../infra/spending.py) before deployment, baseline traffic and fault injection. Failed reads, missing USD spend data or missing email subscriptions block new work. Reset and teardown remain available. The two account-wide cost budgets must have these settings.

| Name | Period and accounting | Actual cost email thresholds in USD |
|---|---|---|
| FestiveOps-Credits20 | USD 20 custom period from 2026-12-19 UTC to 2027-06-12 UTC, excluding credits and refunds | Greater than 1, 5, 10, 15 and 19 |
| FestiveOps-NetCharges | USD 1 monthly, including credits and excluding refunds | Greater than 0.01 |

The operator refuses new work at USD 15 of reported project-period costs to leave USD 5 in reserve, or on any positive monthly net cost. It checks enabled, unexpired USD credits against the remaining allowance. Confirm service eligibility, taxes and alert delivery separately. Other workloads on this account count toward both checks. Do not reset the project period to regain spending room.

AWS billing data can lag. These checks cannot enforce a real-time cap or stop running resources. They apply to the repository operator only. Supervise the lab and export evidence and run make lab-down before expiry. Check for residual assets afterward. The independent expiry timer below requests deletion even when the operator disconnects.

Use budgets:ViewBudget for ongoing reads. Only setup needs budgets:ModifyBudget scoped to the two named budget ARNs. See the [temporary access template](budget-setup-policy.json). Remove that temporary grant after setup. Do not put notification addresses in Git.

## Phase 3 · One-time Mumbai bootstrap

Use a dedicated sandbox. The custom [renderer](../infra/bootstrap.py) reads the local CDK CLI 2.1151.0 bootstrap template (resource version 34) and restricts trust to a named, pathless IAM user in this account. Render it offline from the project root with the development dependencies and the pinned CLI installed.

```sh
npm install --prefix .venv/cdk-cli --save-exact aws-cdk@2.1151.0
mkdir -p cdk.out/bootstrap
.venv/bin/python -m infra.bootstrap > cdk.out/bootstrap/CDKToolkit.json
cfn-lint -r ap-south-1 -t cdk.out/bootstrap/CDKToolkit.json
```

An administrator should confirm that CDKToolkit and the default hnb659fds resources are unused before creating the stack. Never replace a shared bootstrap stack. Review the rendered template and the [execution permissions](../infra/execution.py). In CloudFormation in ap-south-1, create a new stack named CDKToolkit with the rendered template. Set Operator to the lab IAM username. Leave Qualifier and BootstrapVariant at their defaults. Review the named IAM resources before submission. Do not run a second default bootstrap over this stack.

The stack creates a private S3 bucket, an ECR repository, an SSM version parameter, a task permissions boundary, access for the named user and the CDK publishing, deployment, lookup and CloudFormation roles. There is no customer-managed KMS key. These are persistent resources. The S3 bucket is retained on stack deletion. Images, storage, uploads and requests can cost money. Use the lab account only. Some networking, load balancing and service discovery grants cover multiple resources in Mumbai. The budget checks run in the project operator, not in IAM. A direct CDK deployment bypasses them.

After CREATE_COMPLETE, run make aws-preflight under the operator identity. Confirm the version is 34 and verify role assumption before any lab deployment. A missing FestiveOps-Sale stack is expected before the first run. Lab operations such as injecting faults require separate runtime permissions. Bootstrap alone starts no sale workloads.

## Phase 3 · Zone lookup and operator access

Before live synthesis, the [operator](../infra/operator.py) assumes the existing CDK lookup role for 15 minutes and calls ec2:DescribeAvailabilityZones. It selects two distinct available standard zones in Mumbai. The [synthesizer](../infra/sale.py) supplies them as account and Region context before constructing the VPC. It rejects missing context and subnet mismatches before running CDK. Offline synthesis uses no AWS credentials.

For the operator, retain the existing preflight and bootstrap policies. Have an administrator add the [operator policy](sale-operator-policy.json) as FestiveOpsSaleOperator after replacing every ACCOUNT_ID with the sandbox account number. The ECS resource patterns assume long service and task ARNs and CloudFormation-generated names. Verify against actual physical names after creation. Recheck the policy if the stack name or CDK logical IDs change. The health read covers all target groups in Mumbai. UpdateService can change other settings on checkout and primary, so keep this grant with the operator only. Do not attach it to the application's roles.

Run the tests in [test_sale_access.py](../tests/test_sale_access.py) before deployment. These tests check generated names and simulated discovery, not effective IAM permissions. Verify ecs:ListTasks before launch because the cleanup command checks for an active driver before deletion.

## Phase 3 · Automatic lab cleanup

The persistent FestiveOps-Cleanup stack in Mumbai uses [cleanup.yaml](../infra/cleanup.yaml). It owns a dedicated EventBridge Scheduler group, an expiry role and the limited scheduler permissions attached to the CDK execution role. Keep this stack and CDKToolkit intact. They contain no running lab tasks. The expiry role can request normal deletion only for FestiveOps-Sale with the expected Purpose and AutoCleanup tags and with Owner and Expires present. Scheduler enforces timing. The IAM policy does not compare the clock to the expiry.

Set LAB_EXPIRES to an absolute timestamp with an offset up to four hours ahead. The clock includes setup time. The live sale template creates the enabled expire-sale timer before the other resources. Its UTC start is rounded up to a whole second. Its target uses the unique CloudFormation stack ID, so an old invocation cannot delete a replacement lab. At expiry the scheduler requests deletion, with up to two delivery retries over four minutes and another invocation every five minutes while the timer exists. AWS performs teardown asynchronously. The schedule is removed last, including during early manual cleanup.

Save measurements before the deadline. Automatic deletion does not wait for evidence export or a running load driver. The operator allows a five-minute margin after a planned run. Use make lab-down for early cleanup. Verify DELETE_COMPLETE in CloudFormation, check for residual ECS tasks, network interfaces, load balancers and storage, and investigate any DELETE_FAILED events promptly. Timer retries cannot repair an IAM denial or a stuck dependency. The bootstrap bucket and images remain. Budget alerts and the operator spending checks are separate from this timer.

### Phase 3 monitoring access

The [optional monitoring policy](sale-monitoring-policy.json) is separate from the runtime operator grants. Replace ACCOUNT_ID only in a private copy. Review the regional scope before attaching anything. GetMetricData permits reading other metrics in Mumbai. Omit that statement if the operator must have lab-only visibility and use an already authorized observer for metrics. DescribeAlarms and DescribeAlarmHistory target the three generated alarm names. DescribeLogStreams, FilterLogEvents and GetLogEvents target the generated lab log group and its streams. Pass explicit names from stack outputs when reading them.

On 19 December 2026, IAM simulation denied these six actions for the operator. The draft alone allowed all six representative reads and implicitly denied a metric query outside Mumbai and five reads against unrelated resources. These checks cover representative requests only. No grant was attached by this check. Recheck the resource names after changing the CDK constructs.
