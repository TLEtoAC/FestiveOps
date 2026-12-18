<!-- Integrator | Phase 3 | Local sale stack evidence and live acceptance gaps -->
# Phase 3 · phase-3/sale-lab · 2026-12-18 · BLOCKED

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

## Local evidence and review

Both Linux amd64 images built locally. The network-isolated driver import passed. The cumulative suite passed 88 Python tests and six Java tests. Both parcel cases still produce the expected outcomes. CDK synthesized the sale template locally. Hosted CI and AWS remain unverified.

R4 identified ambiguous deployment scope, stale timing settings, waiter rollback and incomplete baseline checks. The live synthesis path now binds the verified account and Region, checks a configuration digest, rechecks expiry and verifies actual service state. The driver reports probe latency and rejects empty or unhealthy baseline traffic. The alternate payment revision uses a neutral name. Keep operator metadata out of future model context. No failovers.

Architect verdict **BLOCKED** for live acceptance. No cloud resources were deployed. The reported credit balance does not confirm budget alerts, coverage or an approved lab spend. CDK CLI and bootstrap readiness, live per-task distribution, baseline health, two calibrated reproductions of each fault, alarm evidence, reset and teardown remain unverified. Expiry is a guard for new trials and requires supervised cleanup. No Phase 4 work or Phase 3 merge.

## Phase 3 preflight follow-up · 2026-12-18

The USD 20 credits-only ceiling is approved. STS succeeded in ap-south-1. CloudFormation returned OptInRequired and SSM returned SubscriptionRequiredException. Credit, budget, quota and ECS discovery reads were denied. The CDK CLI was installed locally and its list command identified the offline assembly. No deployment, bootstrap, model call or spend. The live gate remains blocked. See the [AWS checklist](../aws-setup.md).
