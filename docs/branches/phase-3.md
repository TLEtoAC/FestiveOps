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
