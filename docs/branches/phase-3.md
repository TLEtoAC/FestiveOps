<!-- Integrator | Phase 3 | Local sale stack evidence and live acceptance gaps -->
# Phase 3 · phase-3/sale-lab · 2026-12-19 · BLOCKED pending live acceptance

[Project handoff](../../README.md) · [Runbook](../../TESTING.md)

**Current state.** Deployment is paused. The original sandbox has two persistent setup stacks. The workload stack was absent at the last inspection. The December 18 sections below are chronological evidence.

Base f13ab35. [Setup, run commands and expected results](../../TESTING.md) · [AWS access and costs](../aws-setup.md)

## Changes

| Path | Purpose |
|---|---|
| lab/shop | Corretto 21 Spring Boot checkout and synthetic payment, structured logs, conditional orders, HTTP and role tests |
| lab/load | Bounded Locust traffic, independent probe and customer counters in complete UTC minutes |
| environments/sale-lab/lab.toml | Central settings for sizing, traffic, delays and alarm thresholds |
| infra/sale.py | Opt-in CDK workload stack and runtime permissions |
| infra/operator.py | Explicit account checks, deployment, baseline, isolated faults, reset and scoped deletion |
| tests/test_sale.py, tests/test_load.py, tests/test_standards.py | Template, operator, metric and documentation regression checks |
| Makefile, CI, .gitignore | Cumulative checks, Java 21 setup and local build exclusions |
| Knowledge and test guides | CHANGELOG records outcomes, DECISIONS adds ADR 005, FLOW describes service calls, DOCUMENTATION covers API and units, LEARN traces the duplicate test. TESTING and AWS setup describe live checks. |

## AWS design

| Services | Use |
|---|---|
| CDK, CloudFormation, ECR | Package and deploy two Linux amd64 assets through CDK bootstrap storage |
| VPC, security groups, internal ALB | Two AZs, only the load task reaches the ALB, only the ALB reaches checkout |
| ECS Fargate, Service Connect, Cloud Map | Separate checkout, primary and standby services with private discovery and one-off traffic |
| DynamoDB | Disposable on-demand synthetic orders keyed by orderId |
| IAM, STS | Verify operator account and separate task permissions from deployment authority |
| CloudWatch Logs, metrics and alarms | Three-day logs, latency, saturation, customer outcomes and failure signals |

## Local evidence and review · 2026-12-18

Both Linux amd64 images built locally. The network-isolated driver import passed. The cumulative suite passed 88 Python tests and six Java tests. Both parcel cases still produce the expected outcomes. CDK synthesized the sale template locally. Hosted CI and AWS remain unverified.

R4 identified ambiguous deployment scope, stale timing settings, waiter rollback and incomplete baseline checks. The live synthesis path now binds the verified account and Region, checks a configuration digest, rechecks expiry and verifies actual service state. The driver reports probe latency and rejects empty or unhealthy baseline traffic. The alternate payment revision uses a neutral name. Keep operator metadata out of future model context. No failovers.

Architect verdict **BLOCKED** for live acceptance. No cloud resources were deployed. The reported credit balance does not confirm budget alerts, coverage or an approved lab spend. CDK CLI and bootstrap readiness, live per-task distribution, baseline health, two calibrated reproductions of each fault, alarm evidence, reset and teardown remain unverified. Expiry is a guard for new trials and requires supervised cleanup. No Phase 4 work or Phase 3 merge.

## Phase 3 preflight follow-up · 2026-12-18

The USD 20 credits-only ceiling is approved. STS succeeded in ap-south-1. CloudFormation returned OptInRequired and SSM returned SubscriptionRequiredException. Credit, budget, quota and ECS discovery reads were denied. The CDK CLI was installed locally and its list command identified the offline assembly. No deployment, bootstrap, model call or spend. The live gate remains blocked. See the [AWS checklist](../aws-setup.md).

## 2026-12-19 · Setup completed, workload paused

The December 18 permission and activation errors are historical. The operator enabled billing visibility, installed the scoped policies and confirmed a credits-only limit. No account identifiers, notification addresses, balances, unrelated assets or raw provider transcripts are included here.

| Work | Evidence and limits |
|---|---|
| Budget protection | Two budgets and all six email subscription thresholds matched through AWS APIs. Inbox delivery was not exercised. Read-only spending checks passed before deployment. Empty budget responses no longer crash the report. |
| CDKToolkit | CloudFormation reached CREATE_COMPLETE. The bootstrap version was 34. The operator assumed deploy, lookup, file and image roles. All ten live ECS task and execution roles inherited the expected boundary in synthesis. |
| Workload access | The attached managed policy matched the rendered seven-action policy. A task listing outside the cluster scope was denied. IAM simulation allowed the intended operations and denied standby changes and unrelated role passing. No workload write was exercised. |
| Zone resolution | The assembly used ap-south-1a and ap-south-1b after the real lookup. The synthesized manifest had no missing context. |
| Cleanup | FestiveOps-Cleanup reached CREATE_COMPLETE. IAM simulation allowed deletion of a tagged sale stack and denied untagged and bootstrap targets. The schedule group was empty. The live timer has not run. |
| Deployment attempt | Docker responded and the CDK comparison identified one new stack. The operator paused the deployment request. Subsequent read-only inspection found no sale stack, ECS cluster, lab load balancer or lab timer. The bootstrap bucket and repository were empty at that check. |

### Implementation and test map

- [Bootstrap](../../infra/bootstrap.py), [execution policy](../../infra/execution.py) and [bootstrap tests](../../tests/test_bootstrap.py) cover deployment trust and role permissions. [Task tests](../../tests/test_task_boundary.py) compare live-target and offline templates.
- [Operator](../../infra/operator.py), [sale synthesis](../../infra/sale.py) and [access tests](../../tests/test_sale_access.py) cover zone discovery and generated resource naming.
- [Spending](../../infra/spending.py) and [billing tests](../../tests/test_spending.py) keep recovery commands available on failed reads. [Preflight](../../infra/preflight.py) has a missing-list regression in [test_sale](../../tests/test_sale.py).
- [Cleanup template](../../infra/cleanup.yaml) and [timer tests](../../tests/test_cleanup.py) cover order of creation, UTC conversion, expiry bounds, scope and metadata. See [operator checks](../../TESTING.md) for Guard and lint commands.

### Gate and next review

The initial 88-test Python run above predates the safeguards. The expanded local suite passed 109 Python tests and six Java tests. Both replay outcomes matched. Four bootstrap Guard checks and three cleanup checks passed. Sale linting reported two zone literals on a resolved assembly and a redundant target-group dependency. No end-to-end deletion or production recovery is claimed.

The independent review identified a telemetry permission gap and a difference between driver success and baseline acceptance. Confirm CloudWatch metric, alarm history and log reads before launch. Inspect first-failure stack events if resource handlers require additional permissions. Do not grant broad access preemptively.

**Architect verdict · BLOCKED for live acceptance.** Resume only on operator instruction. Require a baseline, two independently measured trials of each of the three faults, reset and recovery after each, no scenario leakage, exported evidence, verified teardown and residual cost review. No Phase 4 implementation or merge. No failovers.

### 19 December 2026 · First live deployment after the pause

- The operator authorized deployment. The budget check reported zero gross and net spend and USD 112.46 in enabled credits before deployment. Billing data can lag. The monitoring draft was simulated separately and left unattached. AWS Core supplied the independent observer.
- The first attempt failed at SaleExpiry. CloudFormation required milliseconds on StartDate. The only resource in the rolled-back stack was the deleted schedule. The empty stack record was removed after verifying ownership. Updated the renderer and regression test to include .000Z after rounding up to whole UTC seconds.
- On retry the timer was ENABLED with the original 19:24:34 UTC start, five-minute recurrence and a DeleteStack target matching the immutable sale stack ID. The stack reached CREATE_COMPLETE. Checkout, primary and standby each reached 1/1 in ap-south-1a. The single internal ALB target was healthy.
- The local suite passed 115 Python and six Java tests, both replays and seven Guard rules. The driver now rejects sparse, missing and unhealthy complete minutes. The latency check remains external.

#### Baseline evidence · 19 December 2026 UTC

The five-user, 300-second driver exited successfully. CloudWatch GetMetricData returned complete series. Each row covers one whole UTC minute. The independent probe is excluded from customer counts.

| Minute | Attempts | Completed | Failed | Probe | Heartbeat | ALB target p95 (ms) |
|---|---:|---:|---:|---:|---:|---:|
| 15:35 | 300 | 300 | 0 | 1 | 1 | 89.72 |
| 15:36 | 300 | 300 | 0 | 1 | 1 | 23.53 |
| 15:37 | 300 | 300 | 0 | 1 | 1 | 18.17 |
| 15:38 | 300 | 300 | 0 | 1 | 1 | 16.16 |

**Baseline passed.** The partial startup minute at 15:34 had a 2,376.64 ms p95, above the steady-state threshold. Both partial minutes were excluded per the full-window rule. CPU, failed count and target latency alarms were OK at readback. Log streams existed for all four task types. Do not infer cold-start readiness or multi-zone recovery from this result.

**Still open.** Two trials of each fault with reset and recovery evidence, scenario isolation, observed deletion and residual cost review. The schedule requests deletion, which can fail. Check CloudFormation and retained bootstrap assets separately. No fault was injected during this baseline.

### 19 December 2026 · Six live fault trials

Each row summarizes four complete UTC minutes. Peak p95 and average checkout CPU refer to the worst minute in the row. [CloudWatch evidence](faults-20261219.json) includes metric samples and alarm history. Keep these trial labels outside agent inputs.

| Run | UTC minutes | Attempts | Completed | Failed | Probes passed | Heartbeats | Peak p95 ms | Peak CPU % |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Surge 1 | 15:59–16:02 | 9600 | 9600 | 0 | 4 | 4 | 192 | 30.2 |
| Surge 1 recovery | 16:07–16:10 | 1200 | 1200 | 0 | 4 | 4 | 10 | 3.2 |
| Outage 1 | 16:13–16:16 | 1200 | 0 | 1200 | 0 | 4 | 9 | 4.1 |
| Outage 1 recovery | 16:20–16:23 | 1200 | 1200 | 0 | 4 | 4 | 12 | 3.5 |
| Surge 2 | 16:26–16:29 | 9600 | 9600 | 0 | 4 | 4 | 68 | 16.1 |
| Surge 2 recovery | 16:32–16:35 | 1200 | 1200 | 0 | 4 | 4 | 10 | 3 |
| Outage 2 | 16:38–16:41 | 1200 | 0 | 1200 | 0 | 4 | 8 | 3.4 |
| Outage 2 recovery | 16:45–16:48 | 1200 | 1200 | 0 | 4 | 4 | 11 | 3 |
| Slow 1 | 17:06–17:09 | 795 | 795 | 0 | 4 | 4 | 1524 | 2.4 |
| Slow 1 recovery | 17:15–17:18 | 1200 | 1200 | 0 | 4 | 4 | 12 | 3 |
| Slow 2 | 17:25–17:28 | 795 | 795 | 0 | 4 | 4 | 1518 | 2.5 |
| Slow 2 recovery | 17:34–17:37 | 1200 | 1200 | 0 | 4 | 4 | 14 | 3 |

All six recoveries passed. Outages triggered the failed count alarm twice and slow payment triggered the latency alarm twice. Both 40-user surges stayed below thresholds. Higher traffic is deferred by operator request. The first surge reset attempted an unnecessary task revision update and was denied. The corrected reset changes only drifted settings. Both revision trials used a temporary four-role PassRole policy scoped to ECS tasks. AWS confirmed normal payment restored, healthy target, policy detached and deleted, and cleanup timer enabled. Teardown, cost review, surge calibration and scenario isolation review remain open.

### 20 December 2026 IST · Manual shutdown

CloudFormation initially failed on ecs:DeregisterTaskDefinition for all five task revisions. Retried deletion retaining only those five records and separately deregistered them, verifying INACTIVE for each. CloudFormation reached DELETE_COMPLETE. Verified absence of the lab cluster, ALB, ENIs, VPC, table, logs and timer. Bootstrap storage remained (252,306,419 ECR bytes and 106,564 S3 bytes). Budget alerts and setup stacks were preserved. Before redeployment, fix and test the execution role's deregistration permission. Automatic deletion alone would have encountered the same blocker.

### 20 December 2026 UTC · Second live deployment

CloudFormation updated CDKToolkit. ECS requires a wildcard resource for deregistration. IAM simulation allowed the dedicated execution role to deregister in Mumbai and denied the US East control. The deployment created a fresh stack with an enabled timer bound to its ID, one healthy target and three stable services. [Stack snapshot](deployment-20261220.json) and [redacted measurements](faults-20261220.json) contain no credentials or operator IDs.

| Full minutes UTC | Profile | Completed / attempts | Failed | Worst p95 ms | Peak CPU % |
|---|---|---:|---:|---:|---:|
| 03:46–03:49 | Baseline | 1,200 / 1,200 | 0 | 16.9 | 11.7 |
| 03:52–03:55 | 200 users | 46,772 / 46,789 | 17 | 1397.6 | 95.3 |
| 03:58–04:01 | Recovery | 1,200 / 1,200 | 0 | 10.3 | 3.3 |
| 04:04–04:07 | 200 users | 46,244 / 46,244 | 0 | 606.0 | 68.4 |
| 04:10–04:13 | Recovery | 1,200 / 1,200 | 0 | 10.0 | 3.0 |

The first surge triggered error, CPU and latency alarms. The error alarm tracks count, so even 17 failures among 10,763 attempts in one minute triggered it below the 1% rate threshold. Latency and CPU improved during the first surge before any reset. The second surge stayed within thresholds. Neither manual return to the baseline establishes a causal benefit from scaling. Two repeatable saturation breaches remain unproven.

The capacity section stores a later ECS snapshot. Its Checkout, Primary and Standby arrays hold running count, desired count, rollout state, deployment count and deployment update time. maxByMinute uses maximum checkout memory percent and maximum CPU percent for both payment services during surge minutes. The policy preview treats this as historical context only.

### 20 December · Verified teardown

The operator initiated early shutdown after exporting measurements. CloudFormation reported DELETE_COMPLETE for the sale stack and all 57 resources without manual deregistration. The lab cluster, load balancer, network interfaces, VPC, orders table, logs and timer were absent on a separate read. The persistent bootstrap, stored assets, cleanup role and budgets remain. This proves a stack deletion under the revised policy. Scheduled invocation at expiry was not exercised.
