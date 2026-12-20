<!-- Operator record | Phase 1 | UTC preflight history and pending work -->
> **2026-12-20 | Local Phase 4 through Phase 8 update**
> Aligned telemetry, added conditional payment routing, durable worker checkpoints, independent approval proof, operator commands and offline evaluation. See the [current verification runbook](docs/local-acceptance.md). Earlier deployment records describe their original revisions.

# Changelog

## 2026-12-18 07:08 UTC · Phase 1 · Codex preflight · No Astra session

- PF-01 recorded native Python and shell tools in [DOCUMENTATION](DOCUMENTATION.md) for repeatability.
- PF-02 recorded STS success and the budget permission failure in the [branch report](docs/branches/phase-1.md) to keep cost approval open.
- PF-03 recorded the provider requirement in [ADR 001](DECISIONS.md), the current [flow](FLOW.md), [debugging notes](LEARN.md) and [operator checks](TESTING.md). Engineering access and live proof remain open.
- No council failover or closed implementation tasks.

## 2026-12-18 08:04 UTC · Phase 1 · Codex · No live Astra session

- A1 established the package, lock, doctor, CI and documentation checks for reproducibility under [ADR 002](DECISIONS.md).
- C1 added a typed read port and isolated replay to test deadlines and evidence scope.
- L1 synthesized S3 and ECR foundations to review exposure before deployment.
- A1 added the explicit Strands smoke path and [operator tests](TESTING.md) to verify a fresh tool result.
- R1 and A1 closed duplicate call ID, metadata and identity review findings in replay. The [branch report](docs/branches/phase-1.md) records open live and cost checks. No failovers.

## 2026-12-18 08:12 UTC · Phase 1 · Codex · Provider revision

- A3 replaced the exclusive runtime binding with explicit provider selection under [ADR 003](DECISIONS.md), retaining the Astra shortcut.
- R3 found ambient OpenAI headers could reach a third-party API. A3 added configuration and connection checks, disabled redirects and added regression tests.
- A3 updated all five knowledge documents, the [test guide](TESTING.md) and [AWS checklist](docs/aws-setup.md). Live proof and billing confirmation remain open. No failover.

## 2026-12-18 08:42 UTC · Phase 1 · Codex · Operator override

The operator deferred live testing after two timeouts and requested continued development. See [the gate record](docs/branches/phase-1.md). Budget verification still precedes deployment.

## 2026-12-18 08:48 UTC · Phase 2 · Codex · No live model

- S2 implemented the parcel simulator and virtual clock for deterministic incident reproduction.
- C2 added typed decisions, registry, policy, independent verification, version checks, replay CLI and CI under [ADR 004](DECISIONS.md).
- R2 found negative counts could produce false recovery. C2 closed the defect with validation and a regression test. No failovers. See [branch evidence](docs/branches/phase-2.md).

## 2026-12-18 09:11 UTC · Phase 3 · Codex · No live model

- L3 implemented the synthetic shop and tested idempotency and failures. O3 built the traffic driver and complete-minute accounting.
- I3 added the isolated CDK workload, operator commands and local checks under [ADR 005](DECISIONS.md).
- R4 and I3 addressed account binding, profile drift, expiry, rollback and baseline evidence. No failovers. [Phase 3 report](docs/branches/phase-3.md) records outstanding AWS gates.

## 2026-12-18 10:20 UTC · Phase 3 · Codex · Credit ceiling

Recorded USD 20 of credits-only authorization, checked access and added a redacted preflight with a regression test. Verified CDK CLI 2.1151.0 recognizes the local sale assembly. The [live gate](docs/branches/phase-3.md) remains blocked. No failover.

## 2026-12-19 · Phase 3 · Codex · Infrastructure and handoff

- COST3 fixed empty budget handling and introduced account-wide cost checks and a reserve for new experiments. See [ADR 007](DECISIONS.md).
- IAM3 created the Mumbai bootstrap and verified role assumption. Scoped operator access moved to a managed policy. AZ3 resolved missing account context before deployment. See [ADR 006](DECISIONS.md).
- TTL3 installed the persistent scheduler permissions. The workload template now orders resource creation after the timer and restricts deletion to the tagged stack ID. Live expiry remains untested.
- LIVE3 stopped before the sale workload was created. The [branch report](docs/branches/phase-3.md) separates AWS observations from IAM simulations, offline tests and open trials.
- REVIEW3 updated the [project handoff](README.md), runbooks and five knowledge files. Telemetry access, live calibration, teardown and provider verification remain open. No Astra session or failover.

## 2026-12-19 · Phase 3 · First live baseline

- Corrected the Scheduler timestamp after a timer-only rollback. Verified the enabled schedule against the replacement stack ID.
- Strengthened the baseline driver and added a separately simulated [monitoring policy](docs/sale-monitoring-policy.json). Operator permissions were unchanged.
- Recorded [four complete baseline minutes](docs/branches/phase-3.md) with 1,200 completed checkouts and zero failures. Fault trials and teardown verification remain open.

## 2026-12-19 · Phase 3 · Fault trials

- [Six trials and six recoveries](docs/branches/phase-3.md) completed. Outage and latency breaches reproduced twice each. Higher-load calibration deferred.
- Reset now skips unchanged services and passes task roles only for revision changes. Temporary IAM access removed after testing.

## 2026-12-20 · Live surge calibration and incident replay

- Changed the Phase 3 surge profile to 200 users. [One trial breached the limits](docs/branches/phase-3.md) and one stayed healthy. Both recovery checks passed.
- Fixed the Mumbai CloudFormation execution policy for task deregistration. Left the operator's role-passing scope unchanged.
- Added [the offline review](demo/index.html), durable local intake, AWS queue and DynamoDB adapters, a read-only optional investigator, a policy preview and [reproduction commands](TESTING.md).

## 2026-12-20 04:45 UTC · Phase 3 evidence and Phases 4–8 scope review

- Reconciled the two monitoring commits with the original plan. Added the [phase review](docs/implementation-review.md) and [eight-trial CSV](docs/branches/trial-results.csv).
- Replayed both exports twice in a fresh SQLite database. The second pass preserved all 29 timeline records with no new entries. The 03:52 policy preview proposed two replicas for review and held the four-replica request.
- Updated the [task ledger](docs/tasks.md) to supersede the pause entry. This review changed documentation and exported evidence only. Codex performed the review without a live model decision, AWS changes or session failover.

## 2026-12-20 08:08 UTC · Step 1 · Live Gemini smoke and Windows CDK shim

- Verified live `gemini-2.5-flash` two-turn Strands tool exchange via `festiveops.adapters.llm.smoke` (`mode=live`, `execution=false`, matching `response_model=gemini-2.5-flash` and exact synthetic echo).
- Wired [infra/cdk_cli.py](infra/cdk_cli.py) into [infra/bootstrap.py](infra/bootstrap.py) and [tests/test_bootstrap.py](tests/test_bootstrap.py) so Windows resolves `cdk.cmd` instead of the POSIX shim.

## 2026-12-20 08:27 UTC · Step 2 · Persistent runner checkpoints

- Added `StateStore` protocol in [core/ports.py](src/festiveops/core/ports.py), moved `State` and `Event` to [core/contracts.py](src/festiveops/core/contracts.py) (re-exported by [core/runner.py](src/festiveops/core/runner.py)), and typed `Runner.store` against `StateStore` under [ADR 010](DECISIONS.md).
- Added [SqliteRunnerStore](src/festiveops/adapters/sqlite_runner_store.py) with atomic `BEGIN IMMEDIATE` version checks and restart/concurrency tests in [tests/test_runner_persistence.py](tests/test_runner_persistence.py).

## 2026-12-20 09:12 UTC · Step 3 · Operator API and DynamoIntake controls

- Extended [DynamoIntake](src/festiveops/adapters/dynamo_intake.py) with `get_incident`, cursor-paginated `events_page`, conditional single-use `record_approval`, and `request_stop`.
- Added IAM-authenticated API Gateway HTTP API v2 handler in [src/festiveops/api/handler.py](src/festiveops/api/handler.py) and tests in [tests/test_api.py](tests/test_api.py). Live AWS deployment of `FestiveOps-Intake` remains gated on Docker Desktop and expanded `CDKToolkit` stack permissions.

## 2026-12-20 09:30 UTC · Step 4 · AWS telemetry observer and Strands DecisionProvider

- Added [AwsSaleObserver](src/festiveops/adapters/aws_observer.py) implementing the core `Observer` port over CloudWatch metrics (p95 seconds→ms conversion, missing-sample rejection), ECS service state, and redacted CloudWatch log reads under [ADR 012](DECISIONS.md).
- Added [StrandsDecisionProvider](src/festiveops/adapters/llm/provider.py) implementing `DecisionProvider` with strict `ReadRequest`/`Proposal` validation, evidence-ID scope checks, and monotonic deadlines, plus tests in [tests/test_aws_observer.py](tests/test_aws_observer.py) and [tests/test_llm_provider.py](tests/test_llm_provider.py).

## 2026-12-20 10:00 UTC · Step 5 · Isolated AWS actuator and reconciliation

- Added [AwsSaleActuator](src/festiveops/adapters/aws_actuator.py) and isolated Lambda entrypoint [actuator/handler.py](actuator/handler.py) supporting allowlisted `set_replicas`, `restore_payment_capacity`, and conditional `switch_upstream` with monotonic fencing tokens, idempotent DynamoDB receipts, and crash reconciliation under [ADR 013](DECISIONS.md).
- Added unit tests in [tests/test_actuator.py](tests/test_actuator.py).

## 2026-12-20 10:15 UTC · Step 6 · Closed-loop worker and deadline fix

- Added [src/festiveops/worker.py](src/festiveops/worker.py) connecting `poll_once` (`SQS → DynamoIntake`) and `process_incident` (`Runner` + `StrandsDecisionProvider` + `AwsSaleObserver` + `AwsSaleActuator`) with `observe` / `dry_run` / `execute` mode guards and operator `stop` checks under [ADR 014](DECISIONS.md).
- Added `monotonic_deadline` flag to [StrandsDecisionProvider](src/festiveops/adapters/llm/provider.py) so virtual `Runner` deadlines work cleanly without wall-clock `time.monotonic()` drift, plus end-to-end tests in [tests/test_worker.py](tests/test_worker.py).
