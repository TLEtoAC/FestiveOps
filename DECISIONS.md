<!-- Operator record | Phase 1 | Constraints inherited from the supplied plan -->
> **2026-12-20 | Local Phase 4 through Phase 8 update**
> Use a scheduled single-concurrency worker and a separately serialized actuator. Keep observe deployments free of mutation roles. Reconcile persisted intents instead of replaying uncertain changes. See the [current verification runbook](docs/local-acceptance.md). Earlier deployment records describe their original revisions.

# Decisions

## ADR 001 · Phase 1 · 2026-12-18 · Provider identity

**Context.** The [plan](FestiveOps-Master-Implementation-Plan.md) requires Astra for engineering and a verified Astra runtime. The local inventory did not establish Astra access.

**Decision.** Preserve the gate until access and the one-tool exchange are demonstrated. Engineering authorization is pending. This records the existing requirement.

**Alternatives considered.** A replay can test fixtures. It cannot prove provider identity. Assuming a Bedrock binding would lack evidence.

**Consequences.** No live integration claim or Phase 2 transition. Storage, action authority, reconciliation and verification decisions remain pending implementation.

## ADR 002 · Phase 1 · 2026-12-18 · Engineering and runtime

**Context.** The operator authorized parallel Codex engineering and selected GPT-6.3 Astra. This supersedes the engineering hold in ADR 001.

**Decision.** Use Codex for development and review. Use the Strands OpenAI Responses provider with explicit Astra identity for live tests. Keep replay test-only.

**Alternatives considered.** Relying on a ChatGPT session does not establish API credentials. Live-only tests would lose deterministic fault coverage.

**Consequences.** Live calls require a separately configured API project. No provider fallback. No gate approval from simulated output.

## ADR 003 · Phase 1 · 2026-12-18 · Operator-selected models

**Context.** The operator requested Gemini, GPT and other providers. This supersedes the Astra-only runtime clauses in ADR 001, ADR 002 and the original plan.

**Decision.** Validate one explicitly configured provider and model per run. Require live tool evidence for the selected binding. Preserve all unrelated phase gates.

**Alternatives considered.** Automatic fallback would change credential routing and evaluation provenance. A native SDK per vendor would add dependencies for providers already offering a common interface.

**Consequences.** A compatible API key and model ID are required. Other protocols need dedicated adapters. Report provider identity for every trial.

## ADR 004 · Phase 2 · 2026-12-18 · Deterministic recovery

**Context.** We need a reproducible incident test without provider availability or an AWS bill.

**Decision.** Use one owner per replay, immutable versioned checkpoints and a virtual clock. A trusted manifest registers a capacity action and a strict upper bound. Only the runner counts fresh windows after observation or intervention.

**Alternatives considered.** Wall-clock sleeps slow tests. External persistence adds deployment dependencies before the concurrency phase.

**Consequences.** Replays are repeatable, with an ordered event for each checkpoint. Process exit discards state. No concurrent claims, crash recovery or live dispatch are supported in this version.

## ADR 005 · Phase 3 · 2026-12-18 · Disposable sale workload

**Context.** Isolate synthetic checkout orders and operator experiments from incident authority.

**Decision.** Use a dedicated opt-in workload stack with internal ALB, two public subnets and task public addresses for outbound HTTPS. Restrict inbound paths by security group. Give only checkout conditional order storage access. Keep all fault controls in a separate operator process.

**Alternatives considered.** A NAT gateway or private service endpoints add standing hourly charges for a short trial. A shared orders and incident table would couple application and control access.

**Consequences.** Public IPv4 is billed. No direct internet ingress is permitted. CDK asset repositories can outlive the stack. A single operator must supervise expiry and teardown. The standby is provisioned for later routing work.

Phase 3 review · 2026-12-18. ADR 005 remains in force. The USD 20 ceiling covers eligible credits only. Account access checks precede any deployment.

## ADR 006 · Phase 3 · 2026-12-19 · Deployment and runtime authority

**Context.** A default CDK bootstrap can confer administrator access. The operator also needs to inspect tasks before teardown. The combined operator grants exceeded the IAM user inline policy limit.

**Decision.** Use a dedicated Mumbai bootstrap with scoped publishing, lookup, deployment and execution roles. Apply a permissions boundary to live task and execution roles. Attach a separate customer-managed operator policy. Supply two verified zones as CDK context before creating the assembly.

**Alternatives considered.** Broad administrator grants simplify setup but widen the impact of mistakes. Fixed zone names couple the assembly to a specific account. Passing a directory with unresolved context left placeholders in the generated subnets.

**Consequences.** The operator can modify checkout and primary services. The bootstrap remains specific to this lab. Review generated names when upgrading CDK. Some regional permissions extend beyond one resource. Use a dedicated sandbox. Collecting telemetry needs further read access. See [AWS setup](docs/aws-setup.md).

## ADR 007 · Phase 3 · 2026-12-19 · Costs and expiry

**Context.** A stopped terminal cannot supervise a running lab. Billing data arrives too late to serve as a shutdown clock. This extends ADR 005.

**Decision.** Check reported spend before new work. Preserve reset and teardown on billing failures. Install the scheduler group and restricted role separately. Make lab resources depend on a timer targeting the unique lab stack ID.

**Alternatives considered.** A laptop timer stops working offline. A recurring account-wide deletion job could touch unrelated workloads. Budget alerts alone cannot enforce an expiry.

**Consequences.** Early manual deletion also removes the timer. Collect evidence before expiry because orders and logs are disposable. Asset storage persists. Failed deletion requires investigation. The first end-to-end expiry test is outstanding.

## 008 · Phase 3 · Restore teardown before a second run

ECS evaluates [DeregisterTaskDefinition](https://docs.aws.amazon.com/service-authorization/latest/reference/list_amazonelasticcontainerservice.html) without resource-level scoping. Yesterday the family-specific grant left five revisions behind and blocked dependent deletion. With explicit approval the CDK execution role now grants that one action on all task definitions in Mumbai. Service updates and cluster deletion keep their existing resource restrictions. This broadens deregistration for every stack using that execution role. The CloudFormation update and full manual teardown succeeded.

## ADR 009 · 2026-12-20 · Phase 3 evidence and Phases 4–8 scope

**Context.** The demo needed reproducible results while provider credentials, live intake and unattended actuation remained unverified.

**Decision.** Use exported CloudWatch samples, SQLite replay and a rule-based assessment for the demo. Keep the Strands investigator opt-in. Treat the checkout proposal as a dry run. Label the operator reset and the separate baseline explicitly.

**Alternatives considered.** A continuously deployed worker would demonstrate real delivery but adds operating cost and needs reliable restart handling. Automatic scaling would need fresh authorization, receipt tracking and a way to recover from an ambiguous result.

**Consequences.** Reviewers can replay the measured outcomes without credentials. The evidence cannot establish live AI diagnosis, automatic repairs or a performance advantage. See the [scope comparison](docs/implementation-review.md) for the remaining tests.

## ADR 010 · 2026-12-20 · Persistent runner checkpoints via StateStore

**Context.** `Runner` previously depended directly on in-memory `MemoryStore` (`ADR 004`), discarding all checkpoint counters, observations and timeline events on process exit.

**Decision.** Define a `StateStore` protocol in `core/ports.py` over `State` and `Event` in `core/contracts.py`, keep `MemoryStore` for fast offline replays, and add `SqliteRunnerStore` in `adapters/` for atomic per-incident SQLite persistence with optimistic `expected` version checks.

**Alternatives considered.** Embedding SQLite directly inside `core/runner.py` would violate the cloud/storage-free core import boundary enforced by `tests/test_standards.py`.

**Consequences.** Restarted `Runner` instances resume from the last committed `State` and `Event` history without replaying completed turns or overwriting newer versions. Distributed multi-worker leases and DynamoDB runner state remain for the AWS intake/worker steps.

## ADR 011 · 2026-12-20 · Operator API over DynamoIntake

**Context.** Phase 4 requires IAM-authenticated operator endpoints (`GET /v1/incidents/{id}`, `/events`, `POST /approval`, `POST /stop`) with single-use approval semantics and `409` conflict handling.

**Decision.** Store incident `META` state (`version`, `status`, `approval_digest`, `stopped_at`) in the existing composite-key DynamoDB table and enforce single-use approvals and stops with `UpdateItem` `ConditionExpression` checks in `DynamoIntake`, exposed through `festiveops.api.handler`.

**Alternatives considered.** A separate approvals table would require cross-table transactions on every stop or approval check.

**Consequences.** Approvals are bound to `expected_version` and `approval_digest` and reject replays or post-stop approvals with `409`. Live AWS deployment requires expanding `CDKToolkit` beyond `FestiveOps-Sale/*` and starting Docker Desktop for `FestiveOps-Sale`.

## ADR 012 · 2026-12-20 · Scoped AWS Observer and Strands DecisionProvider

**Context.** `sale_investigate.py` only read static JSON exports, and `Runner` lacked live CloudWatch/ECS `Observer` and Strands `DecisionProvider` adapters.

**Decision.** Implement `AwsSaleObserver` in `adapters/aws_observer.py` (strictly converting ALB `TargetResponseTime` p95 from seconds to integer ms, rejecting missing datapoints, and redacting ARNs/account IDs/keys in logs) and `StrandsDecisionProvider` in `adapters/llm/provider.py` (validating one typed `ReadRequest` or `Proposal` per turn against `DecisionContext.evidence_ids` and monotonic deadlines).

**Alternatives considered.** Letting the model call CloudWatch/ECS SDKs directly would violate the read-only adapter boundary and bypass core budget/evidence checks.

**Consequences.** `Runner` can now drive live LLM decisions over AWS telemetry schemas without changing `core/`. Live end-to-end execution still requires the isolated actuator and worker loop in Steps 5–6.

## ADR 013 · 2026-12-20 · Isolated actuator with fencing tokens and receipts

**Context.** External ECS `UpdateService` calls cannot share an atomic transaction with DynamoDB, so crashes between dispatch and receipt persistence risk duplicate or stale mutations.

**Decision.** Isolate mutations in `AwsSaleActuator` (`adapters/aws_actuator.py`) and `actuator/handler.py`, enforcing monotonic `LOCK#<target>` fencing tokens, ECS generation/capacity preconditions, idempotent `ACTION#<id>` DynamoDB receipts, and explicit `reconcile()` inspection before retrying ambiguous writes.

**Alternatives considered.** Direct ECS calls from the worker loop without receipts or fencing tokens would allow split-brain scaling during worker replacement.

**Consequences.** Duplicate `action_id` dispatches return the recorded `ActionReceipt` without calling AWS again, stale fencing tokens or oversized targets fail with `409`, and uncertain timeouts resolve via `reconcile()`.

## ADR 014 · 2026-12-20 · Closed-loop worker with mode guards and stop polling

**Context.** All components (SQS/DynamoDB intake, persistent `Runner`, Strands/Gemini provider, CloudWatch/ECS observer, and isolated actuator) existed separately but lacked a unified worker loop enforcing execution modes and operator stops.

**Decision.** Add `festiveops.worker` (`poll_once` + `process_incident`) wrapping `actuator` in `_ObserveOnlyActuator` whenever `mode != "execute"`, rechecking `stopped_at` in `DynamoIntake` before each `Runner.advance()`, and supporting `monotonic_deadline=False` on `StrandsDecisionProvider` for virtual `Runner` deadlines.

**Alternatives considered.** Checking `stopped_at` only at worker startup would allow an in-flight incident to dispatch an action after an operator hits `stop`.

**Consequences.** The full `SQS → DynamoDB → LLM → Actuator → 3-window Verification` loop runs end-to-end offline with `SqliteRunnerStore` persistence and mode/stop safety; live AWS deployment and comparative trials remain for Step 7.
