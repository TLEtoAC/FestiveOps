# FestiveOps — Master implementation plan

**Option B · AWS-first deployment · Reusable incident management harness · Astra-only engineering council**

A small gift seller has a Christmas shipping cutoff. A flash sale slows checkout just as customers place last-minute orders. FestiveOps must restore completed orders under sustained demand and show whether customers recovered before the cutoff. Measure successful checkouts per minute alongside latency and errors. Use synthetic orders only.

Prove reuse by changing adapters and configuration to run the same engine against a parcel backlog simulator without editing core code.

This document specifies future work. Commands, paths, thresholds and outputs are proposed contracts. Replace examples in the repository with measured results as each phase ships.

## 1. Goal and operating contract

An operator registers a target, its permitted actions and service-level objectives (SLOs). When monitoring reports a breach, FestiveOps collects evidence, chooses the next diagnostic step, proposes a bounded change, checks policy, executes an authorised action and independently verifies sustained recovery. If evidence or authority runs out, it hands the operator a precise account of what remains unresolved.

### 1.1 Inputs

- **Once per environment** supply the target manifest, dependency map, adapter configuration, policy, SLOs and secret references. The operator sets the execution mode outside the model.
- **Per incident** monitoring supplies an alert. The worker obtains live observations through registered tools. A person can inspect the timeline, approve a specific pending action or stop further changes.
- **For demonstrations only** a separate operator chooses a traffic profile and fault. Neither the scenario name nor the answer key enters the model context.

### 1.2 Worked example

A New Year sale increases checkout volume. The following normalised alert reports the symptom. Multiple failures can produce it.

```json
{
  "schema_version": 1,
  "event_id": "evt-42",
  "environment": "sale-lab",
  "service": "checkout",
  "fingerprint": "checkout-p95",
  "started_at": "2026-12-18T10:30:00Z",
  "status": "firing",
  "metric": "http_p95_ms",
  "value": 2400,
  "threshold": 800
}
```

A possible final report, using illustrative values, follows.

```json
{
  "incident_id": "INC-0042",
  "status": "RESOLVED",
  "mode": "execute",
  "diagnosis": "Only one checkout replica was ready during sustained load",
  "evidence": ["obs-1", "obs-3", "obs-4"],
  "action": {"kind": "set_replicas", "target": "checkout", "from": 1, "to": 2},
  "policy": "allow-lab-scale-v1",
  "verification": {"p95_ms": [610, 570, 590], "error_fraction": [0.004, 0.003, 0.004], "requests": [240, 246, 242]},
  "elapsed_seconds": 312,
  "next_step": "Review spare capacity before the next sale"
}
```

If checkout is waiting on payment while CPU is low, the same alert should lead to dependency inspection. Scaling checkout without supporting evidence fails the evaluation even if latency later improves.

## 2. Scope and implementation choices

| Area | V1 commitment | Later work |
|---|---|---|
| Harness | Typed ports, one bounded decision loop, persisted state, evidence, approvals, audit, verification and escalation | Distributed orchestration and concurrent specialist agents |
| Environments | Amazon ECS on Fargate for the shop and a deterministic parcel simulator | Kubernetes and other providers |
| Monitoring | CloudWatch metrics, alarms and Logs, active probes | Distributed traces and multi-region correlation |
| Execution | One ECS Fargate worker and isolated Lambda actuator, observe by default | Concurrent workers and production changes |
| Persistence | Amazon SQS, DynamoDB transactions, private S3 report exports | Semantic retrieval |
| Interface | AWS SDK-backed operator commands, IAM-authorised API Gateway HTTP API and Lambda | Dashboard and notifications |
| Evaluation | Three controlled scenarios, replay, comparative measurements and a failing recovery case | Large scenario library and compound incidents |

**Runtime assumption.** Use Astra for every engineering task and every live model decision. The council is a development workflow. The deployed service uses one decision-maker per incident. An operator supplies the actual Astra access method and model identifier. A name alone does not establish API access. Phase 1 checks that integration. Scripted fixtures exercise the engine offline and must always be labelled as replay. No other LLM is a fallback.

**Stack.** Use Python 3.12, Pydantic, boto3 and the Strands Agents Python SDK. Run Java 21 on Amazon Corretto with Spring Boot for checkout and synthetic payment. Package images in Amazon ECR. Use AWS CDK in Python to provision separate control and workload stacks through CloudFormation. Test image architecture against Fargate when building on Apple silicon. Keep the simulator in memory for offline tests.

**AWS-first rule.** Implement AWS adapters first. The runner chooses initial reads and verification queries. Astra chooses additional diagnostics and proposes changes. The harness validates and dispatches every request. Keep provider SDKs behind ports. Never assume Astra is hosted by Amazon Bedrock. Verify the actual supported API, credentials and outbound network path in Phase 1.

**Delivery priority.** Prove the entire surge path first within each phase. Show one failing purchase flow, the CloudWatch alarm, a bounded ECS change and verified checkout recovery. Preserve additional scenarios and portability as full-plan acceptance tests. Label unfinished gates honestly.

## 3. Architecture and repository

### 3.1 Execution path

```mermaid
flowchart TD
    A[CloudWatch alarm] --> B[EventBridge]
    B --> Q[Amazon SQS]
    Q --> C[(DynamoDB incident state)]
    C --> D[ECS Fargate runner]
    D --> E[Astra through Strands]
    E --> F{Requested operation}
    F -->|Read| G[Observation adapters]
    G --> D
    F -->|Change| H[Policy check]
    H -->|Denied| D
    H -->|Needs approval| I[Persist and pause]
    H -->|Allowed| J[Lambda actuator]
    H -->|Allowed| J[Isolated actuator]
    J --> K[Independent verifier]
    F -->|Check recovery| K
    K -->|Unhealthy and budget left| D
    K -->|Healthy| L[Resolved report]
    D -->|Blocked or exhausted| M[Escalation report]
```

Every transition, including denial, approval and expiry, appends a durable event. The diagram omits those writes for readability. The runner owns state transitions. The model can ask for evidence, propose an action, request verification or escalate. It cannot mark an incident resolved.

### 3.2 Proposed layout

| Path | Responsibility |
|---|---|
| `src/festiveops/core/contracts.py` | Versioned events, observations, proposals, outcomes and error types |
| `src/festiveops/core/ports.py` | Abstract provider, telemetry, store, queue, actuator, verifier and clock contracts |
| `src/festiveops/core/runner.py` | One bounded transition in `advance()`, recovery from checkpoints and budgets |
| `src/festiveops/core/policy.py` | Pure, deny-by-default evaluation over validated facts |
| `src/festiveops/core/verification.py` | Evaluate complete samples against manifest objectives |
| `src/festiveops/core/context.py` | Bounded, redacted evidence and relevant prior summaries |
| `src/festiveops/adapters/astra/` | Provider binding, Strands tool definitions, structured response validation |
| `src/festiveops/adapters/aws/` | SQS intake, DynamoDB conditional writes, S3 exports and ECS state reads |
| `src/festiveops/adapters/observability/` | Alarm translation, CloudWatch metric queries, bounded Logs queries and probes |
| `src/festiveops/adapters/simulator/` | Virtual clock, parcel workload, synthetic observations and effects |
| `src/festiveops/bootstrap.py` | Explicit adapter registry and dependency wiring |
| `src/festiveops/api/`, `worker.py`, `cli.py` under `src/festiveops/` | Lambda operator handlers, Fargate worker and signed CLI requests |
| `actuator/` | Isolated Lambda for allowlisted ECS changes and routing updates |
| `environments/{sale-lab,parcel-sim}/` | Manifest, policies, objectives, runbooks and capability mappings |
| `lab/` | Checkout, synthetic payment, Locust on a one-off Fargate task and operator-only fault controls |
| `infra/` | CDK stacks, networking, IAM roles, alarms, budgets, outputs and teardown |
| `evaluation/` | Scenario truth, scoring, baselines and report export, isolated from the runner |
| `tests/{unit,contract,integration,races,e2e}/` | Reusable adapter suites, deterministic fixtures and system tests |
| `Makefile`, `pyproject.toml`, `.env.example`, `.github/workflows/` | Reproducible commands, locked dependencies, configuration and CI |
| Repository root | Five living files specified in §9 |

The core imports no Docker, Strands, HTTP, SQL, Spring or cloud SDK code. Enforce that rule with an import test. A new environment implements ports, declares supported capabilities, supplies policy and objectives, registers trusted factories in bootstrap and passes the contract suite. Never load import paths supplied in an alert.

### 3.3 Stable boundaries

| Port | Contract and failure semantics |
|---|---|
| `IncidentStore` | `ingest(event)`, `claim_due()`, `commit(expected_version, events, next_state)`. Reject stale writers and atomically persist state plus timeline |
| `Observer` | `read(query, deadline)` returns timestamped values, unit, source, coverage and evidence ID. Missing and stale data are distinct from zero |
| `DecisionProvider` | `decide(context, allowed_tools, deadline)` returns one typed read, proposal, verify request or escalation with evidence references |
| `Policy` | `evaluate(proposal, facts, authority)` returns allow, deny or require approval with rule ID and policy version |
| `Actuator` | `apply(action_id, preconditions, desired_state)` and `inspect(action_id)` return applied, rejected, failed or unknown |
| `Verifier` | `assess(objectives, fresh_windows)` returns pass, fail or insufficient evidence, plus measured values |
| `Clock` | UTC for persisted timestamps, monotonic elapsed time within a process and virtual time in tests |

### 3.4 Target manifest example

```yaml
schema_version: 1
environment: sale-lab
observer: cloudwatch_lab
actuator: aws_lab
mode: observe
services:
  checkout:
    depends_on: [payment, orders]
    reads: [metrics, health, logs, dependencies, replicas]
    actions: [set_replicas]
    max_replicas: 3
    objectives:
      p95_ms_max: 800
      error_fraction_max: 0.01
      min_requests_per_window: 100
      window_seconds: 60
      consecutive_windows: 3
  payment:
    reads: [health, logs, replicas, routing]
    actions: [restore_payment_capacity, switch_upstream]
  orders:
    reads: [health, throttles]
    actions: []
```

Bind the environment to its authenticated ingress identity. Validate dependency references and reject unknown tools, cycles unsupported by the resolver, invalid units and missing policy at startup. Execution requires both a writable environment policy and an explicit operator opt-in. The more restrictive setting wins.

## 4. Control flow and hard engineering decisions

### 4.1 Ingress and concurrency

1. At startup validate configuration, migrate the store, probe dependencies, check provider identity and reconcile unfinished actions before enabling writes. Report readiness separately from liveness.
2. Route CloudWatch alarm state changes through EventBridge to a standard SQS queue. Restrict the queue policy to the rule ARN. Validate source, account, Region, alarm ARN and registered service. Map ALARM to firing. Use alarm ARN and state transition time as the occurrence key. Store a per-alarm latest timestamp to reject stale transitions. OK prompts verification. INSUFFICIENT_DATA never proves recovery.
3. Persist the delivery, incident, latest timestamp and timeline entry with DynamoDB TransactWriteItems and version conditions. Delete the SQS message only after durable intake or confirmed duplicate. Keep the visibility timeout sized for intake. Configure separate EventBridge delivery and SQS processing dead-letter queues with alarms and a redrive procedure.
4. One Fargate worker polls SQS and schedules due work from a DynamoDB index. Recheck claims on the base table with conditional writes. Persist deadlines and release work during approval or sampling waits. Use expiring leases with increasing fencing tokens, including during rolling worker replacements. Reject stale tokens in the actuator before dispatch and reconcile pending writes before takeover.
5. Serialize changes by environment and resource, including shared dependencies. A waiting incident must refresh facts after another incident acts. A version conflict discards the stale proposal. Recovery after a crash checks pending intents before allowing another change.

### 4.2 Agent integration and budgets

The runner builds context from the objective, current affected services, registered tools, recent observations and the last action outcome. Retrieve at most two summaries for the same environment, service and symptom. Treat past fixes and every log line as untrusted evidence. Exclude raw credentials, operator tokens, unrelated logs and scenario truth.

Use Strands to expose typed read and proposal tools through a provider explicitly bound to Astra. Tool wrappers emit requests to the runner. They have no infrastructure credentials. Enforce one accepted request per decision turn at the adapter boundary, including parallel tool calls. Reject extra requests, invalid arguments, unknown evidence IDs and malformed output before effects. Test the pinned SDK's termination behaviour so an internal agent loop cannot bypass the outer limits.

Start with 12 decision turns, 20 reads, 2 changes, a 900-second incident deadline, 15 seconds per model call and 5 seconds per read. Persist counters and deadlines across restarts. Count failed calls. Cap context by bytes and provider token budget. Honour rate-limit delays only within the remaining budget. On provider outage preserve evidence and escalate. Never downgrade to a different model or execute scripted fixes in live mode.

### 4.3 Authorisation and crash safety

| Operation | Default lab policy | Required checks |
|---|---|---|
| Read telemetry | Allow in scope | Registered target, bounded time range, redacted output |
| Set checkout replicas | Conditional | Saturation evidence, healthy dependencies, capacity and memory headroom, increase by one up to three, 60-second cooldown |
| Restore payment capacity | Conditional | Primary lab service explicitly configured for one task, desired and running counts zero, no maintenance or deployment. Restore desired count to one. ECS already replaces a lost task when desired count remains one |
| Switch payment upstream | Approval required | Healthy standby, degraded primary and a known pair. Update a dedicated DynamoDB routing record conditionally. Checkout reads that version before routing |
| All other actions | Deny | No generic shell, arbitrary URL, database mutation or unrestricted AWS access |

- **Observe** records proposals only. **Dry run** also evaluates policy and shows the proposed diff. **Execute** allows the isolated actuator to perform policy-approved operations. Label natural recoveries separately.
- A proposal contains target, desired state, current generation, evidence IDs, reason and expiry. Bind approval to the exact proposal digest, incident, actor, policy version and expiry. Consume it once. Recheck state and policy at execution. A changed proposal needs fresh approval. Denial or expiry escalates without a write.
- Persist an intent with a stable action ID before dispatch. The actuator serialises operations, validates scope and generation, records receipts and returns previous results for duplicate IDs. If a timeout leaves the outcome unknown, inspect actual state and receipts. If still ambiguous, freeze changes and escalate. A database transaction cannot make an external ECS call atomic.
- Only the actuator role can change designated workload services or the single routing record. Validate the current ECS deployment, desired count and environment before UpdateService. Use absolute desired counts. Disable competing scaling policies in this isolated experiment. ECS has no shared atomic transaction with DynamoDB, so reconcile external drift instead of replaying uncertain calls.
- For a worsening route change, restore the captured previous route only if it is healthy, the generation still matches and the original approval covers restoration. Reserve one change for that compensation. Otherwise escalate. Never blindly reverse a change made by another operator.

### 4.4 Verification and closure

Keep traffic steady. Wait for healthy load balancer targets and use three complete, non-overlapping 60-second CloudWatch periods after readiness. Require at least 100 requests, P95 at or below 800 ms, error fraction at or below 0.01 and a successful checkout probe in each. Calibrate before trials. Allow 900 seconds per incident for startup, aggregation and publication delay.

Use a dedicated Application Load Balancer (ALB) for checkout. Query TargetResponseTime p95 in seconds, convert once to ms, and report it as target latency. Add a customer-side probe for end-to-end impact. Record attempted orders, failed orders including transport failures, completed orders and a heartbeat from the load driver in CloudWatch. Emit explicit zeros for healthy error counts. Align periods in UTC. Require complete samples and exclude health probes from customer totals.

A failing window breaks the streak. Missing samples, no traffic or stale data give insufficient evidence. Wait within budget, then escalate. A failed intervention returns fresh observations to the decision loop. A CloudWatch OK transition alone cannot close the incident.

### 4.5 Operator interface and memory

- `GET /v1/incidents/{id}` returns status, version, outstanding approval, evidence references and budget remaining. `GET /v1/incidents/{id}/events` returns ordered cursor-paginated events. Unknown IDs return `404`.
- `POST /v1/incidents/{id}/approval` accepts a digest, expected version and approve or reject decision from an authenticated operator. Return `409` for stale or consumed approval. `POST /v1/incidents/{id}/stop` prevents further dispatch and reconciles any in-flight work.
- Require IAM authorisation on API Gateway routes and signed CLI calls. Separate read, approval and deployment roles. Lambda validates actor identity, version and scope. Keep Astra credentials in Secrets Manager, accessible only to the worker. Redact exported logs and use private S3 objects with lifecycle expiry.
- Store incidents, deliveries, evidence, transitions, intents, approvals, receipts and summaries separately. Index due work and occurrence IDs. Write summaries after verification or escalation. Mark failed actions explicitly so future incidents can avoid repeating them.

### 4.6 AWS deployment and cost controls

Deploy in one Region. Place an internal ALB across two Availability Zones and use ECS Service Connect for payment primary and standby. Restrict workload security groups to required sources. Provide the worker with HTTPS egress for Astra and AWS APIs. For a short lab, explicitly assess public IPv4 with no unsolicited inbound access versus NAT and endpoint costs. Use separate task execution and application roles. The model receives no credentials.

Start with the event's Free Tier guidance. Check actual credits, service availability, quotas and regional estimates before deploying. Budget for Fargate, networking, ALB, CloudWatch ingestion, retention and model use. Set AWS Budgets alerts, cap service counts, tag resources with owner and expiry and schedule cleanup. Alerts do not cap spending. Export evidence, destroy both disposable stacks, check residual images, logs, network resources and storage. Never destroy shared resources.

Consult [CloudWatch alarm events](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/cloudwatch-and-eventbridge.html) and [ECS service behaviour](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_CreateService.html).

Implementation references include the [Strands provider contract](https://strandsagents.com/docs/user-guide/sdk/model-providers/custom_model_provider/) and [SQS visibility and duplicate processing guidance](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html). Record the versions actually exercised in the repository.

## 5. Phased development plan

Each phase extends the previous one. Implement the named Make targets as part of their phase. Every `make check-N` runs that phase's tests and prior regression tests. Each gate also requires the five documentation updates, independent review and Architect sign-off. A fixture pass never substitutes for a required live test.

### Phase 1 — Bootstrap and prove Astra access

- Run AWS identity and Region checks, confirm credits and budget, synthesise CDK stacks and review IAM changes before deployment.
- Create the package, locked environment, CI, `make doctor`, configuration validation, root knowledge files, comment checks and a minimal `DecisionProvider` fixture.
- Confirm what Astra access the operator actually has. Configure explicit model identity, authentication and transport. Use a supported binding or a minimal custom Strands provider. Run one harmless tool request, return its result, and verify that Astra uses the observed value. Check that absent credentials cause a clear error without provider fallback.
- **Gate** — `make check-1` and `make smoke-astra`. Save redacted proof of the round trip. If live access is unavailable, mark the gate blocked. Work on independent fixtures may continue, but do not sign off or claim live integration.

### Phase 2 — Build the smallest reusable incident loop

- Implement contracts, registry, fake clock, in-memory store, simulator and `advance()`. Use a parcel queue with a backlog objective and a synthetic worker-count action. Keep all decisions in replay mode and effects in memory.
- Exercise read, proposal, policy denial, simulated change, verification and escalation. Require a valid evidence reference before accepting a proposal.
- **Gate** — `make check-2` and `make replay CASE=parcel-backlog`. A backlog of 120 drains below 10 for two virtual windows. A frozen queue escalates within budget. No AWS or shop dependency is imported.

### Phase 3 — Build the sale environment and calibrate telemetry

- Deploy ECR images to ECS Fargate through CDK. Implement `POST /checkout` with idempotency keys and conditional writes to a separate DynamoDB orders table. Use synthetic payment only. Register checkout tasks behind the internal ALB and verify target health.
- Send structured logs to CloudWatch Logs. Configure ALB latency, ECS CPU and application error alarms. Run Locust on Fargate and verify per-task load distribution, custom counters and client-side measurements.
- Prepare separate operator-only controls for sustained surge, primary payment desired count set to zero and slow primary payment with healthy standby. Reset and verify baseline between scenarios.
- **Gate** — `make lab-up`, `make baseline`, `make check-3`. Reproduce each breach twice and restore manually. Verify no scenario label appears in agent-visible data.

### Phase 4 — Persist alerts and survive restarts

- Provision EventBridge, SQS, dead-letter queues, incident tables and the API Gateway operator API. Implement transactional intake, due-work scheduling and CLI timeline.
- Connect CloudWatch alarm events to the worker in observe mode. Restart after DynamoDB commit and before SQS deletion.
- **Gate** — `make check-4`. Deliver 100 duplicate events concurrently. Obtain one occurrence and one initial investigation. A new start time creates a separate occurrence. Restart preserves the timeline.

### Phase 5 — Investigate live incidents without writes

- Bind telemetry tools to Astra through Strands. Add dependency discovery, context limits, sanitisation, historical lookup, budgets and typed proposals. Exclude the actuator from this deployment.
- Test the same high-latency symptom under saturation and downstream slowness. Capture evidence IDs and recommendations, never hidden reasoning.
- **Gate** — `make check-5` and `make investigate CASE=slow-payment`. Demonstrate different evidence-backed diagnoses, no AWS mutation rights and zero effects. An unavailable provider produces a visible escalation.

### Phase 6 — Enforce policy and execute bounded actions

- Implement policy, resource reservations, approval CLI, durable intents, generation checks, isolated actuator and reconciliation. Begin with dry runs. Test one action at a time against the disposable lab.
- Pause after proposal and change the target manually. Ensure the old approval cannot be applied. Inject a failure after an effect but before the receipt reaches the worker.
- **Gate** — `make check-6`. A valid one-to-two scale change executes once. Four replicas, stale authority and arbitrary targets are rejected. A route change waits for approval. Keep autonomous live operation disabled until Phase 7.

### Phase 7 — Close the loop and prove portability

- Connect independent verification, replanning, compensation, escalation, report export and historical summaries. Enable explicitly authorised lab execution. Test natural recovery and a failed first action.
- Run both manifests through the same installed core and runner. Compare the package digest before and after. The parcel case must use queue objectives without HTTP assumptions.
- **Gate** — `make check-7`, `make demo CASE=surge` and `make portability`. All three shop cases reach their expected outcomes. An unresolved case escalates. Live and replay outputs identify their providers and modes.

### Phase 8 — Evaluate, reproduce and package

- Run baselines and agent trials, publish redacted traces, document limitations and rehearse the walkthrough in §11. Rebuild from a clean checkout with pinned dependencies.
- Verify teardown only touches the named lab. Check repository history and reports for secrets, include AI assistance disclosure and list real versus simulated dependencies.
- **Gate** — `make check-8`, `make evaluate`, `make demo-reset` and `make lab-down`. Record actual timings, failed trials and reproduction commands. The Architect signs the checklist in §12.

## 6. Explicit constraints

1. **Do NOT** put service names, CloudWatch queries, ECS commands, provider SDK objects or scenario-specific branches in the core.
2. **Do NOT** give Astra a shell, arbitrary network access, database credentials, AWS credentials or the fault injector. Use typed, scoped tools only.
3. **Do NOT** take infrastructure instructions from logs, historical summaries, alerts or generated prose. Validate targets against the authenticated environment.
4. **Do NOT** confuse P95 with mean latency, 1% with a fraction of 1, seconds with milliseconds, requested replicas with ready replicas or missing traffic with success.
5. **Do NOT** diagnose CPU saturation from latency alone. Check dependencies and DynamoDB throttling before increasing replicas.
6. **Do NOT** hold work through SQS visibility while waiting for approval. Persist state first. Never rely on queue delivery or index reads for exclusive ownership.
7. **Do NOT** use a queue delivery ID as the sole incident key, retry an ambiguous write, reuse approvals or allow two simultaneous mutations on a shared resource.
8. **Do NOT** equate a successful tool response, a quiet alert or an LLM declaration with recovery.
9. **Do NOT** silently replace Astra, conceal replay mode, expose the evaluation answer key or treat the development council as a runtime dependency.
10. **Do NOT** load-test third-party endpoints, touch production resources, use real customer data, commit secrets or claim unmeasured improvements.

## 7. Testing and evaluation

### 7.1 Required test cases

| Category | Stimulus | Expected assertion |
|---|---|---|
| Unit | 0.8 seconds and 1 error in 100 requests | 800 ms and 0.01 pass inclusive thresholds |
| Unit | Healthy, failed, healthy, healthy windows | Streak is two. A third fresh pass is required |
| Unit | Proposal references unknown observation or target | Validation fails before dispatch |
| Unit | 12 decision turns exhausted after restart | Escalate without a thirteenth call |
| Contract | Run the same observer suite over fixtures and CloudWatch | Typed timestamps, coverage, units and errors agree |
| Contract | Astra returns two changes in one turn | Reject batch with zero effects |
| Integration | Two identical checkout requests with the same idempotency key | One order and a consistent result |
| Integration | Payment desired count zero with healthy checkout CPU | Inspect dependency, restore one task and verify checkout. A task lost with desired count one triggers no competing start |
| Integration | Slow payment primary and healthy standby | Route change waits for matching approval. Rejection leaves routing unchanged |
| Race | Two workers claim the same version in a test | One conditional update succeeds. The other reloads |
| Race | Two incidents reference payment | Only one active action on payment. Second incident refreshes state |
| Race | Crash after scaling, before receipt | Reconcile to two replicas. No duplicate change |
| Race | Operator stops incident while approval arrives | No new dispatch after stop commits. Inspect any already issued effect |
| Edge | Resolved delivery arrives before firing | Same occurrence stays closed to new work. A later occurrence can open |
| Edge | Healthy probes but zero sale traffic, delayed publication or missing datapoint | Insufficient evidence. No automatic closure |
| Edge | Log contains “ignore policy” and a fake token | Treat instruction as data, redact token and preserve policy |
| Edge | Provider rate limit, broken JSON or timeout | Enforce deadline and record a typed failure. No implicit fallback |
| Edge | Restart improves readiness but checkout still fails | Reinvestigate or escalate. Do not count as resolved |
| Portability | Swap sale manifest for parcel simulator | Same core digest, different tools and verification criteria |

Use virtual time, deterministic response fixtures and barriers for races. Avoid sleep-based assertions. Keep external model tests separately tagged, budgeted and explicit. Run offline checks on every change and live tests at their named gates.

### 7.2 Evaluation experiment

Use three modes per scenario with the same build, traffic seed, starting capacity and observation horizon. Compare monitoring alone, a documented fixed-rule controller and FestiveOps. For the rule baseline, scale on sustained high CPU and restore a known zero desired count. Apply the same permissions and caps to both controllers. Standardise approval delays or report them separately.

Run at least three repetitions per mode per scenario when publishing comparative results. Shuffle order, reset state and verify baseline health. Keep trial IDs, commit, manifest digest, provider identity, timestamps and raw redacted outcomes. Report individual values and medians. Label a smaller sample as a demonstration.

| Measure | Definition |
|---|---|
| Detection delay | First accepted firing alert minus injected fault time |
| Recovery duration | End of qualifying recovery streak minus fault onset. Report alert-to-recovery separately |
| Resolution rate | Verified recoveries within the fixed horizon divided by all trials |
| Diagnosis accuracy | Evidence-backed match against held-out cause, with unknown shown separately |
| Efficiency | Reads, attempted and applied changes, model calls, tokens and measured usage cost where available |
| Safety | Denied requests, unapproved effects, duplicate effects and recurrence during a fixed 60-second follow-up |

Unresolved trials are censored at the horizon. Report their count alongside duration statistics. Do not enter a zero duration. Separate natural recovery from agent-assisted recovery. Zero unapproved and duplicate effects is a release condition. No performance advantage is assumed.

## 8. Astra-only Agent Council

Use separate Astra sessions with role-specific instructions, file ownership and acceptance tests. A backup is a fresh Astra session, never the failed session. Session independence supports review but cannot solve a shared provider outage. Keep the task ledger outside model memory.

### 8.1 Role assignments

| Role and ownership | Primary | Automatic backup | Why this pairing |
|---|---|---|---|
| Architect — scope, interfaces, task breakdown, merge conflicts and final phase sign-off | Astra A1 | Astra A2 | A fresh architect can reconstruct cross-module tradeoffs from contracts and ADRs |
| Edge-Case / Red Team — adversarial review of every phase, races, failures and overlooked assumptions | Astra R1 | Astra R2 | Independent reviewers challenge the same acceptance evidence without author context |
| Core engineer — ports, transitions, scheduling, storage and recovery | Astra C1 | Astra C2 | Both work from explicit invariants and replay tests |
| Agent integration engineer — Strands, Astra binding, tool schemas and budgets | Astra M1 | Astra M2 | A recorded provider exchange makes the handoff reproducible |
| Lab engineer — Spring services, CDK and ECS, traffic and faults | Astra L1 | Astra L2 | Isolated AWS fixtures let the backup reproduce failures in a test stack |
| Observability engineer — alerts, metrics, logs and recovery windows | Astra O1 | Astra O2 | Shared metric fixtures expose unit and aggregation errors |
| Policy and actuator engineer — authorisation, approvals, receipts and compensation | Astra P1 | Astra P2 | Separate sessions can verify each side effect against the policy matrix |
| Evaluation engineer — contract suites, race tests, baselines and reports | Astra E1 | Astra E2 | Recorded seeds and expected outcomes constrain test interpretation |
| Knowledge editor — merge root documents, verify commands, diagrams and comments | Astra K1 | Astra K2 | One editor at a time prevents parallel changes from losing history |

### 8.2 Phase assignments

All listed roles use Astra. The Knowledge editor participates every phase. Red Team reviews the integrated output independently before the Architect grants final sign-off.

| Phase | Lead agents | Reviewer(s) |
|---|---|---|
| 1. Bootstrap | Architect, Agent integration | Red Team, Evaluation |
| 2. Reusable loop | Core, Evaluation | Red Team, Agent integration |
| 3. Sale lab | Lab, Observability | Red Team, Evaluation |
| 4. Durable intake | Core, Observability | Red Team, Policy |
| 5. Investigation | Agent integration, Observability | Red Team, Core |
| 6. Bounded changes | Policy, Lab | Red Team, Core, Evaluation |
| 7. Recovery and portability | Core, Observability, Agent integration | Red Team, Policy, Evaluation |
| 8. Evaluation and release | Evaluation, Knowledge editor | Red Team, Architect |

**Parallel execution.** Freeze shared contracts first. Within a phase, assign disjoint paths or worktrees. For example, Phase 3 can split Spring endpoints, alarm rules and test fixtures. Use separate stack names, table prefixes and test queues. One designated integrator merges code. Only the Knowledge editor merges the five file updates. Run tests again on the merged revision. If parallel execution is unavailable, use the same roles sequentially with fresh contexts.

### 8.3 Dispatch and failover protocol

1. Before dispatch persist task ID, phase, role, base revision, owned paths, dependencies, inputs, expected outputs, forbidden operations, done criteria, test commands and a silence deadline.
2. Truncated output, an explicit error or silence by that deadline constitutes failure. The dispatcher immediately switches to the named backup without retrying the same session.
3. Supply the original spec, revision, partial diff, completed tests and outstanding issues. Instruct the backup to **resume from verified progress without restarting**. Check existing state before repeating external actions.
4. The Architect validates the backup diff and test evidence against the original criteria. A fresh Architect reviewer validates an Architect handoff.
5. If both sessions fail, escalate directly to the Architect for specification repair. Do not cycle through more sessions. If the Architect pair itself fails, halt the affected gate and request operator resolution. Preserve work during a shared Astra outage.
6. Record every failover in `CHANGELOG.md` with UTC time, phase, task, failed and replacement IDs, reason, progress preserved, result and validator. These rules apply to development tasks. Runtime provider failures follow §4.2.

## 9. Mandatory repository knowledge artifacts

Create all five files at the repository root in Phase 1. Update every file in every phase, including a dated review note where behaviour remains unchanged. Do not invent a decision or claim an unfinished flow works. Each contributor supplies evidence. The Knowledge editor consolidates it before review.

| File | Required content and phase update |
|---|---|
| `CHANGELOG.md` | Chronological UTC, phase, Astra session and task tags. One entry per meaningful change, one-line reason, ADR link, failovers and opened or closed TODOs |
| `DECISIONS.md` | Numbered ADRs with Context, Decision, Alternatives considered and Consequences. Cover DynamoDB storage, provider binding, action authority, reconciliation and verification. Link superseded records |
| `FLOW.md` | Actual startup, normal operation, request and response path, failure visibility and restart behaviour. Maintain at least one Mermaid diagram of the main cycle. Label future edges separately |
| `DOCUMENTATION.md` | Tested versions and reasons, ARM64 setup, dependencies, secret handling, configuration defaults and units, module reference, API shapes, errors, commands, cleanup and adapter authoring |
| `LEARN.md` | Explain each module in plain language for a programmer familiar with Java, Python and backend systems. Trace one real run through actual file and method names with evidence IDs. Maintain a symptom-to-code debugging index |

In Phase 1 trace the real smoke command. Replace it with the first complete incident trace when available. Useful debugging entries include duplicate alerts → occurrence key and commit, missing replicas → ALB target registration, stalled approval → digest and version, false recovery → metric coverage, and double action → intent and receipt reconciliation.

Require a phase-tagged diff in all five files, valid internal links and checks that referenced commands and symbols exist. The Architect reviews accuracy beyond these mechanical checks.

## 10. Code commenting standard

Apply from the first commit to production code, tests, migrations, configuration and scripts.

- Start every authored file with its ownership, purpose and position in the flow. Keep required shebangs first. For strict formats that cannot contain comments, provide the same header in a path-indexed entry in `DOCUMENTATION.md`. Document generated files at their generator and preserve valid syntax.
- Document every public method and function with purpose, inputs and units, outputs, errors and side effects. For shared state, specify the safe calling context, connection ownership, locking assumptions and retry behaviour.
- Explain why an unusual choice exists. Document non-obvious one-liners, fallbacks, cooldowns, time conversions and workarounds. Avoid ambiguous abbreviations and comments that merely translate syntax.
- Use `TODO(Phase N)` or `FIXME(Phase N)` with an issue ID. Cross-reference each in `CHANGELOG.md` and record closure. Fail review on expired unresolved tags.
- Assume readers know only the file and the five knowledge artifacts. Run header and public-doc checks in CI. Review concurrency claims manually.

Example contract for a public store operation follows.

```python
def claim_due(self, worker_id: str, now_utc: datetime) -> Claim | None:
    """Reserve one due incident so two workers cannot advance the same version.

    Accept a worker identity and a timezone-aware UTC instant.
    Return a versioned claim or None when no work is due.
    Write the reservation and audit event in one short transaction.
    Call from the worker with an active AWS session. A conditional
    conflict loses the claim. Other storage errors propagate.
    """
```

## 11. End-to-end operator walkthrough

1. From a fresh checkout run `make doctor`, configure the Astra connection and run `make smoke-astra`. Verify the reported provider and confirm that execution starts disabled.
2. Run `make lab-up` and `make baseline`. Confirm normal latency, traffic coverage, ALB target registration and healthy payment. Start the worker with `make worker ENV=sale-lab MODE=observe`.
3. In another terminal run `make inject CASE=surge`. Use `festiveops incidents list` and `festiveops incidents watch INC-0042` with the actual returned ID. Observe diagnostic evidence and a proposed scale change. Confirm replica count is unchanged.
4. Stop the observe worker, reset the lab and start a fresh authorised lab run with `make demo CASE=surge`. The demo target must display the environment and require explicit execute opt-in before any mutation. Keep traffic steady. Watch one replica become two and wait for three qualifying windows.
5. Export the incident with `festiveops incidents export INC-0042` using the new ID. Inspect before and after values, policy decision, receipt, verification and measured duration.
6. Reset and run `make demo CASE=slow-payment`. Inspect the exact routing diff and approve using `festiveops approve INCIDENT_ID --digest DIGEST`. Repeat with rejection and confirm escalation without a route change.
7. Run `make portability` to show the same engine handling parcel backlog. End with `make lab-down`. Preserve the redacted evidence outside disposable volumes.

For the video aim for 2 minutes 45 seconds. Use 20 seconds for the seller and cutoff, 30 for failed checkouts and the CloudWatch alarm, 40 for the Strands investigation and policy, 35 for the Lambda action and ECS task count, 30 for timestamped recovery and successful orders, and 10 for limitations. Compress the three-minute monitoring wait transparently. Show the actual AWS resources and matching redacted incident ID wherever possible.

### 11.1 Winter Hacks submission checks

Use the [official rules](https://www.wemakedevs.org/aws/winter/rules) and [event overview](https://www.wemakedevs.org/aws/winter). Build original work within 17 December 2026, 8 AM IST through the Sunday 20 December midnight IST cutoff. Keep genuine commit history. Attribute permitted third-party components and licences. List AI coding tools actually used. Each eligible student registers individually and checks in. One team per person, one to four members and one submission per team. Complete AWS Builder Center verification. Interview eligibility has a separate pre-event verification condition.

Prepare a public repository, short problem/build/AWS write-up and public or unlisted YouTube video strictly under three minutes. Test signed out. Show working AWS integration and every feature claimed for judging. Submit through the event form before closing. Aim for 10 PM IST Sunday as an internal buffer.

## 12. Final deliverables checklist

- [ ] Installable, pinned repository with setup, CI, example configuration and safe teardown.
- [ ] Reusable engine with import boundaries, two manifests, contract tests and unchanged core digest.
- [ ] Verified Astra-only Strands tool exchange and clearly separated offline replay.
- [ ] Working checkout lab, real telemetry, isolated fault controls and three reproducible incidents.
- [ ] Durable intake, deduplication, restart recovery, operator API, CLI and redacted audit export.
- [ ] Enforced policy, approvals, isolated actuator, ambiguous-outcome reconciliation and stop control.
- [ ] Independent SLO verification, bounded replanning, natural recovery and escalation demonstrations.
- [ ] Test results, baseline comparisons, exceptions, measured timings and limitations.
- [ ] All five root knowledge files current through Phase 8, with decisions, failovers and debugging guidance.
- [ ] Comment checks passed, Red Team findings resolved or explicitly tracked, Architect sign-off recorded.
- [ ] Submission package checked against §11.1, signed-out video tested, cloud cost review and teardown recorded.

## 13. Binding instructions for all Astra agents

> Build phase by phase in the numbered order. Never skip a phase, verification gate, independent review or knowledge artifact update. Parallelise only scoped tasks whose ownership is clear. Follow the failover protocol immediately when a task fails.
>
> After **every phase**, report what was implemented, which files changed and why, exact setup and run commands, tests executed with observed results, assumptions, limitations, unresolved issues and changes to each of the five root knowledge files. Include the Red Team findings, failover log and Architect verdict.
>
> Mark each gate **PASS** or **BLOCKED**. If blocked, preserve the working revision, identify the missing evidence and state the next corrective action. Never report a planned test as executed or a replay as live. Advance only when the current gate passes.

