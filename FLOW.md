<!-- Operator record | Phase 1 | Observed preflight and pending gates -->
> **2026-12-20 | Local Phase 4 through Phase 8 update**
> The scheduled path takes alarm deliveries through a conditional lease, observation, proposal, optional approval, durable intent, reconciliation and independent verification. See the [current verification runbook](docs/local-acceptance.md). Earlier deployment records describe their original revisions.

# FestiveOps flows

## Phase 1 · 2026-12-18

```mermaid
flowchart TD
    A[make check-1] --> B[Offline CDK synthesis]
    B --> C[Replay and template assertions]
    D[make smoke-astra] --> E{Configured?}
    E -->|No| F[Exit before network]
    E -. Yes, pending live proof .-> G[Strands requests one sample]
    G --> H[Validate complete turn]
    H --> I[Generate value and return tool result]
    I --> J[Require exact echo or fail]
```

The offline path and missing credential branch ran. Replay also exercised the exchange with synthetic streams. The smoke process has no persistent state. A restart creates a fresh challenge. No worker runs yet.

## Phase 1 revision · 2026-12-18

The diagram's smoke entry is now make smoke-llm. The operator selects a provider, model and corresponding credential. configure rejects conflicting settings. bind chooses Responses for OpenAI or Chat Completions for Gemini and compatible endpoints. Each validates both provider responses before reporting success. No automatic fallback occurs. The Astra shortcut remains available. Live `gemini-2.5-flash` tool exchange was verified on 2026-12-20 (`mode=live`, `execution=false`).

## Phase 2 · 2026-12-18 · Actual offline incident cycle

```mermaid
flowchart TD
    A[Validate TOML and select trusted factory] --> B[Create isolated clock, ports and store]
    B --> C[Request replay decision within budget]
    C --> D[Read and record scoped observation]
    D -->|Breach| C
    D -->|Healthy| H
    C --> E[Check proposal against evidence and policy]
    E -->|Denied| F[Escalate]
    E -->|Allowed| G[Set simulated capacity once]
    G --> H[Advance one window and sample]
    H -->|More samples needed| H
    H -->|Budget exhausted| F
    H -->|Required streak| I[Resolve]
```

Each advance commits one version and event. A failed sample resets the streak. Invalid observations or failed ports escalate. Terminal calls are inert. The CLI prints the timeline. Restarting with `MemoryStore` starts a new simulation; restarting with `SqliteRunnerStore` reloads the last committed `State` and `Event` timeline and resumes from that checkpoint.

## Phase 3 · 2026-12-18 · Proposed cloud path with locally tested components

The operator validates scope and account, then synthesizes an account-bound assembly for CDK deployment. Baseline and injection require matching owner, profile digest, service counts and target health. A one-off Locust task posts synthetic requests to the internal ALB. Checkout reads the order first, calls synthetic payment over Service Connect and inserts conditionally. A repeated key returns the same completion. Failed payment returns 503.

Complete UTC minutes go to CloudWatch, including separate probe timing. Reset restores normal capacity and verifies the actual revision. A failed launch can leave a fault active. Inspect before resetting. A process restart cannot resume a launch automatically. No cloud path or alarm has been observed yet.

Phase 3 review · 2026-12-18. The read-only preflight collects independent account checks before the existing operator path. The initial preflight stopped on subscription and authorization errors. The December 19 update below supersedes that status.

## Phase 3 · 2026-12-19 · Deployment and expiry

The setup stacks and the read-only checks ran in Mumbai. The workload portion below is implemented but has not run to completion. See [operator commands](TESTING.md) and [pause evidence](docs/branches/phase-3.md).

```mermaid
flowchart TD
    A[Operator confirms scope and expiry] --> B[Verify identity, alerts, spend and credits]
    B -->|Missing or unsafe| X[Refuse new work]
    B -->|Allowed| C[Check for an existing stack and resolve two zones]
    C --> D[Validate template, subnet placement and tags]
    D -->|Incomplete| X
    D --> E[Review CDK changes and publish assets]
    E --> F[Create expiry schedule first]
    F --> G[Provision lab resources]
    G --> H[Check health and run bounded traffic]
    H --> I[Export evidence and confirm stack ID]
    I --> J[Manual deletion]
    F -->|At expiry even if disconnected| K[Scheduler requests deletion by ID]
    J --> L[CloudFormation removes lab and timer]
    K --> L
```

A restarted operator must inspect live state. A repeated deployment refuses an existing sale stack. Reset and teardown remain independent of billing queries. Expiry runs in AWS even when local commands stop. A failed delete can leave resources behind. Check stack events, task state and remaining network resources before opening another run.

## Phase 3 evidence into durable intake

CloudWatch exports → normalized alarm transitions → local SQLite receipts and work items → measurement-based suggestions → fresh-window verification. A repeated delivery after a lost acknowledgement leaves one work item. A later ALARM starts another occurrence. An OK message prompts verification. Idle telemetry is insufficient evidence. The AWS variant routes exact alarm ARNs through EventBridge and SQS into DynamoDB. It has offline test coverage only. There is no connection from this observer to a live actuator.

## 20 December · Phase 3 evidence and Phases 4–7 execution boundaries

```mermaid
flowchart TD
  A[Live synthetic checkout traffic] --> B[CloudWatch metrics and alarm history]
  B --> C[Redacted daily exports]
  C --> D[Local SQLite replay]
  D --> E[Transition timeline and fresh measurement checks]
  C --> F[Rule-based assessment]
  F --> G[Offline viewer with trial labels]
  C --> H[Checkout policy preview]
  H --> I[Review or hold · no dispatch]
  C -. Optional provider call tested with fakes .-> J[Validated citation or escalation]
  B -. Separate stack tested offline .-> K[EventBridge and SQS]
  K -. One-message consumer .-> L[DynamoDB receipt and work index]
```

The CLI, viewer and policy preview read the same evidence independently. The dashboard does not subscribe to SQS. The live operator ended the surge or restored the payment service. Phase 8 packages the measurements for comparison.

## 20 December · Step 3 · Operator API & DynamoIntake

`GET /v1/incidents/{id}`, `GET /v1/incidents/{id}/events`, `POST /v1/incidents/{id}/approval`, and `POST /v1/incidents/{id}/stop` in `festiveops.api.handler` require IAM caller identity (`403` otherwise) and route directly to `DynamoIntake` conditional `UpdateItem` and consistent-read `Query` operations (`409` on stale version, wrong digest, consumed approval, or stopped incident). Tested offline with botocore-validated stubs; live deployment awaits `CDKToolkit` scope expansion and Docker Desktop.

## 20 December · Step 4 · Live Telemetry Observer & Strands DecisionProvider

`StrandsDecisionProvider.decide(...)` sends `DecisionContext` to the configured Strands model (`gemini-2.5-flash`) and validates a single `ReadRequest` or `Proposal` citing only known `evidence_ids`. `AwsSaleObserver.read(...)` queries CloudWatch `GetMetricData` and ECS `DescribeServices`, converting p95 seconds to milliseconds and raising `ValueError` on missing samples; `read_recent_logs` redacts ARNs, account IDs, and tokens.

## 20 December · Step 5 · Isolated Actuator & Reconciliation

`actuator/handler.py` delegates fenced proposals to `AwsSaleActuator.execute_action(...)`, which checks `ACTION#<id>` receipts for idempotency, advances `LOCK#<target>` fencing tokens conditionally, validates ECS generation/bounds (or conditional routing generation), applies the bounded change once, and persists `ActionReceipt`. Ambiguous timeouts call `reconcile(...)` to inspect live AWS state before recording the outcome.

## 20 December · Step 6 · Closed-Loop Worker

`festiveops.worker.poll_once` consumes an SQS alarm into `DynamoIntake`, and `process_incident` drives `Runner.advance()` with `SqliteRunnerStore`, `AwsSaleObserver`, `StrandsDecisionProvider`, and `AwsSaleActuator` (or `_ObserveOnlyActuator` when `mode != "execute"`), rechecking `stopped_at` before each transition until `RESOLVED`, `ESCALATED`, or `STOPPED`.
