<!-- Integrator | Phase 1 | Dispatch ledger -->
Base 91def74. User approved parallel Codex engineering in place of Astra engineering. Shared input is the master plan sections 3, 5, 9 and 10. No deployments, credential access, Git operations or writes outside owned paths by delegates. Deadline for silence 08:15 UTC. Backups are fresh Codex sessions with the same scope and verified progress.

| Task | Role | Ownership | Dependencies and acceptance |
|---|---|---|---|
| L1 | Lab | infra/, tests/test_infra.py | aws-cdk-lib, constructs. python -m infra.app synthesizes two minimal safe configurable stacks offline, pytest tests/test_infra.py |
| C1 | Core | src/festiveops/core/, tests/test_core.py | Pydantic v2. Minimal DecisionProvider fixture, replay only, pytest tests/test_core.py |
| A1 | Integrator | remaining files | provider smoke, locking, CI, docs, make check-1 after L1 and C1 |
| R1 | Red Team | read only | review integrated tree after L1 C1 A1, identify gate blockers and test gaps, inspect make check-1 |

## Phase 1 provider revision · 2026-12-18

Base 01995fa. Operator replaced Astra exclusivity with user-selected LLMs. Same constraints as above, silence deadline 08:25 UTC.

| Task | Role | Ownership | Dependencies and acceptance |
|---|---|---|---|
| A3 | Integrator | provider bindings, tests, commands, knowledge artifacts | OpenAI, Gemini and compatible endpoint selection, make check-1 |
| R3 | Red Team | read only | review credential routing and protocol enforcement after A3 binding changes, report concerns |

## Phase 2 · 2026-12-18

Base 8428675. Input §5 Phase 2 and frozen core/contracts.py. No cloud, provider, secrets or Git operations by delegates. Deadline 09:15 UTC, fresh Codex backups on failure.

| Task | Role | Ownership | Dependencies and acceptance |
|---|---|---|---|
| S2 | Simulator | src/festiveops/adapters/simulator/, environments/parcel-sim/, tests/test_simulator.py | Implement virtual clock, deterministic queue, TOML and replay decisions against frozen contracts. pytest tests/test_simulator.py |
| C2 | Core | remaining code and docs | bounded versioned transitions, registry, cumulative checks and two replays |
| R2 | Red team | read only | inspect integrated loop and test make check-2 |

## Phase 3 · 2026-12-18

Base f13ab35. Scope §5 Phase 3, §4.4 and §10. No credentials, Git changes, deployment or live traffic by delegates. No external messages. Silence deadline 09:30 UTC. Fresh Codex backup with same scope on failure.

| Task | Role | Ownership | Dependencies and acceptance |
|---|---|---|---|
| L3 | Lab | lab/shop/ | Spring Boot Java 21 synthetic checkout/payment image and idempotency tests via Maven |
| O3 | Observability | lab/load/, tests/test_load.py | Locust image, synthetic metrics, offline unit tests |
| I3 | Integrator | infra/, tests/test_sale.py, operator tools and documentation | CDK synthesis, scoped controls, cumulative checks |
| R4 | Red team | read only | integrated review, report deployment blockers and gaps |

## Phase 3 · 2026-12-19 · Handoff after the operator pause

| Task | Scope | Evidence |
|---|---|---|
| COST3 | Credit checks, gross and net alerts, local spending checks | AWS readback and offline denial tests |
| IAM3 | Mumbai bootstrap, bounded task roles, deployment access and scoped operator grants | Role assumption, policy comparison and IAM simulations |
| AZ3 | Resolve two available zones before synthesis | Live lookup and manifest checks |
| TTL3 | Schedule teardown independently of the operator machine | Cleanup stack created, trigger and tags tested offline, live expiry pending |
| REVIEW3 | Independent implementation and documentation review | Driver versus baseline discrepancy and telemetry permissions recorded in the [branch report](branches/phase-3.md) |
| LIVE3 | Workload, baseline, faults, recovery and teardown | Paused. No active workload observed. |

Codex coordinated the work. The separate execution-role and task-boundary reviews completed. No model session failover was used. The handoff updates the five knowledge files and preserves the original implementation plan.

## 20 December 2026 · Phase 3 through Phase 8 review

This entry supersedes the 19 December pause above. The [implementation review](implementation-review.md) maps each item to evidence.

| Task | Result | Next acceptance check |
|---|---|---|
| LIVE3 | Eight live trials and eight healthy follow-up baselines. Second deployment deleted all 57 resources. | Repeat saturation twice under comparable conditions. Observe scheduled deletion separately. |
| INTAKE4 | Local persistence and replay passed. AWS infrastructure and client tested offline. | Test queue redelivery and restart with live DynamoDB. |
| DIAG5 | Offline diagnosis and simulated provider exchange passed. | Verify one scoped live read and citation. |
| POLICY6 | Preview only. Two replicas proposed, four rejected. | Add approval, isolated execution and crash reconciliation. |
| VERIFY7 | Full-minute recovery checks passed after operator resets. | Hold demand steady through a real bounded intervention. |
| DEMO8 | Video, viewer, write-up and CSV available. | Comparative evaluation, signed-out checks and submission remain open. |

Parallel Codex work covered the viewer and CDK intake, the report and DynamoDB adapter, SQLite persistence and the optional investigator. The primary session integrated them, ran the AWS experiments and checked shutdown. The AWS control-plane stack was not deployed.

## 2026-12-20 08:08 UTC · Step 1 · Live Gemini smoke and Windows CDK shim

- `STEP1` verified live `gemini-2.5-flash` tool round-trip (`festiveops.adapters.llm.smoke`) and fixed Windows `cdk.cmd` resolution in `infra/bootstrap.py` and `tests/test_bootstrap.py`.
- `STEP2` added `StateStore` protocol in `core/ports.py`, `SqliteRunnerStore` in `adapters/sqlite_runner_store.py`, and restart/concurrency tests in `tests/test_runner_persistence.py`.
- `STEP3` extended `DynamoIntake` with incident reads, cursor-paginated events, single-use approvals, and stop control, and added `festiveops.api.handler` + `tests/test_api.py` (offline verified; live `FestiveOps-Intake` deployment awaits Docker Desktop and `CDKToolkit` stack scope).
- `STEP4` added `AwsSaleObserver` (`adapters/aws_observer.py`) and `StrandsDecisionProvider` (`adapters/llm/provider.py`) with offline unit tests (`tests/test_aws_observer.py`, `tests/test_llm_provider.py`).
- `STEP5` added `AwsSaleActuator` (`adapters/aws_actuator.py`), `actuator/handler.py`, and `tests/test_actuator.py` for fenced, idempotent execution and crash reconciliation.
- `STEP6` added `festiveops.worker` (`src/festiveops/worker.py`) and end-to-end closed-loop tests (`tests/test_worker.py`). Live AWS deployment and trials remain for Step 7.
