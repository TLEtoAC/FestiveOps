<!-- Integrator | Phase 3 | Project handoff and evidence index -->
# FestiveOps

FestiveOps investigates service incidents and tests whether a proposed fix actually restores customer experience. It starts with a small question. If checkout gets slow during a sale, should the operator add checkout capacity, restore a failed payment service, or investigate a slow dependency? A complete payment outage can even look fast when errors return immediately.

**20 December · Winter Hacks.** For a gift shop facing its Christmas shipping cutoff, a fast response can still mean a failed purchase. In one measured outage, all 1,200 purchases failed even though the worst full-minute p95 was below 10 ms.

[Implementation review and deferred work](docs/implementation-review.md) · [All eight trial results (CSV)](docs/branches/trial-results.csv)

[Watch the 108-second captioned demo](demo/FestiveOps-demo.mp4)

**Try it in a browser.** Open [demo/index.html](demo/index.html) locally. Switch between failed purchases, order counts, latency and CPU. All eight trials replay real synthetic AWS traffic. No credentials are required. See the [short write-up](docs/winter-hacks.md) and [measurement record](docs/branches/phase-3.md).

| Milestone | Evidence | Remaining work |
|---|---|---|
| [Phase 1 · Foundation](docs/branches/phase-1.md) | Local package, provider contract tests and storage templates. Integrated in `8428675`. | Live model exchange deferred after two timeouts. |
| [Phase 2 · Incident replay](docs/branches/phase-2.md) | Both deterministic cases passed. Integrated in `f13ab35`. | In-memory state lasts for one process. |
| [Phase 3 · Sale lab](docs/branches/phase-3.md) | Workload and controls in `e0c6aab`, preflight in `a229fd2`, live results in `1d9f591` and `1bafdab`. The second deployment was deleted successfully. | **Baseline passed** with 1,200 completed checkouts in four full minutes. Eight trials and eight recovery checks completed. One of two 200-user runs triggered all three alarms. |
| Phase 4 · Intake | Local persistent replay and concurrent duplicate tests. EventBridge, SQS and DynamoDB code tested offline. | Live queue, worker restart, API and lease validation. |
| Phases 5–7 · Decisions | Rule-based diagnosis, mock-tested Strands investigator, policy preview and measured recovery checks. | Live model investigation, approvals, isolated execution and sustained-load recovery. |
| Phase 8 · Evaluation | [Replay](demo/index.html) and [operator checks](TESTING.md). | End-to-end comparison of automated response and baselines. |

The sales demo runs in observation mode. Operators reset the service. No live autonomous worker or payment processor is involved. The [master plan](FestiveOps-Master-Implementation-Plan.md) describes the full design.

## Try the working incident loop

Use Python 3.12, uv and Make. These commands run locally without an AWS account, Docker, a provider key or real orders. Run them from the repository root.

```sh
uv sync --locked
make replay CASE=parcel-backlog
make replay CASE=parcel-frozen
```

Compare the two JSON timelines. Each starts with 120 parcels, one worker and one arrival per virtual second. The provider is scripted. Its proposal cites the first observation and asks for two workers. The runner checks the evidence and the current generation before applying the change.

| Observation | Backlog case | Frozen case |
|---|---|---|
| Initial read, second 0 | 120 parcels | 120 parcels |
| First verification, second 60 | 60 parcels | 120 parcels |
| Seconds 120 and 180 | Two consecutive readings below 10 | No qualifying readings |
| Final outcome | RESOLVED at 180 seconds after four reads | ESCALATED at 900 seconds after sixteen reads |

Both cases apply one change. A successful change request alone cannot close an incident. The frozen run reaches its deadline and preserves the reason for escalation. Its successful CLI exit means the replay reproduced the expected failure.

### How the decision loop works

```mermaid
flowchart LR
    M[Manifest and trusted factory] --> R[Runner]
    R --> D[Scripted decision provider]
    D -->|Read| O[Scoped observation]
    O --> R
    D -->|Proposal and evidence IDs| P[Policy check]
    P -->|Allowed| A[Simulated capacity change]
    P -->|Denied| E[Escalate]
    A --> V[Independent verification]
    V -->|Fresh healthy samples| C[Resolve]
    V -->|More time available| V
    V -->|Deadline| E
```

- [Bootstrap](src/festiveops/bootstrap.py) chooses a registered adapter and loads the [parcel manifest](environments/parcel-sim/manifest.toml). The [simulator](src/festiveops/adapters/simulator/__init__.py) implements the clock and queue.
- [Contracts](src/festiveops/core/contracts.py) and [ports](src/festiveops/core/ports.py) keep cloud and provider clients out of the core. [Runner](src/festiveops/core/runner.py) commits versioned events and enforces the limits of 12 decisions, 20 reads, two changes and 900 virtual seconds.
- [Policy](src/festiveops/core/policy.py) checks authority, target, evidence and generation. [Verification](src/festiveops/core/verification.py) requires consecutive fresh samples. Restarting the CLI starts another run.
- The separate [model smoke test](src/festiveops/adapters/llm/smoke.py) checks whether a configured OpenAI, Gemini or compatible endpoint can request a tool and return its fresh value. The provider and credentials are chosen explicitly. No live model result has been accepted. Running a replay does not call this endpoint.

## What the sale lab will run

The following is the **intended deployment**. The lab has its own synthetic data and operator controls. The incident runner does not control it yet.

```mermaid
flowchart LR
    L[One-off Locust driver] -->|HTTP 80| B[Internal load balancer]
    B -->|HTTP 8080| C[Checkout]
    C -->|Service Connect| P[Primary payment]
    C -->|Conditional write| T[(Synthetic orders)]
    S[Standby payment]
    L -->|Customer counts and probes| W[CloudWatch]
    B -->|Target response time| W
    C -->|CPU and logs| W
```

1. The [driver](lab/load/driver.py) generates a new idempotency key per order. Its separate probe measures customer-visible latency. [Window accounting](lab/load/metrics.py) excludes probes from customer totals and publishes closed UTC minutes.
2. [Checkout](lab/shop/src/main/java/festiveops/shop/Checkout.java) reads the order consistently, performs configured CPU work, calls [synthetic payment](lab/shop/src/main/java/festiveops/shop/Payment.java) and conditionally stores a row. Reusing a completed key returns success. Concurrent requests may repeat the stateless payment call. The conditional write prevents a second order row.
3. A dependency failure returns HTTP 503. A healthy local health endpoint alone cannot demonstrate successful checkout. Standby is provisioned separately and automatic failover is future work.
4. The [CDK template](infra/sale.py) defines three ECS services with one task each, plus a temporary driver. Each task requests 0.5 vCPU and 1 GiB. The internal load balancer spans two subnets. Tasks can run in either zone. This does not guarantee redundant placement.
5. Tasks use public IPv4 for outbound access. Security groups restrict inbound traffic to the driver, load balancer, checkout and payment paths. There is no NAT gateway. The order table is separate from any future incident state.

### Experiment plan and acceptance

The [lab profile](environments/sale-lab/lab.toml) defines these initial values. The hypotheses still need calibration on Fargate.

| Trial | Operator change | Evidence to collect |
|---|---|---|
| Baseline | Five users for 300 seconds | Three complete healthy minutes, target count and actual task revisions |
| Surge | 200 users, ramping at five per second | Checkout CPU, target p95, request totals and error fraction |
| Payment down | Primary desired count becomes zero | Failed orders, dependency errors and target health |
| Slow payment | Primary uses the alternate revision with a 1,500 ms delay and a 3,000 ms timeout | Latency, CPU and payment health compared with surge |

Require at least 100 customer attempts per minute, consistent totals, a heartbeat, a successful probe, target p95 no higher than 800 ms and failed fraction no higher than 1% for a healthy baseline. CloudWatch reports ALB target latency in seconds and the probe in milliseconds. The CPU alarm threshold is 75%. The error alarm uses failed count. The driver requires at least three consecutive full minutes with 100 or more completions, zero failures and a successful probe in each. Verify published CloudWatch samples and ALB latency independently.

## AWS footprint and safeguards

| Component | Last verified state | Lifetime |
|---|---|---|
| CDKToolkit | Created in ap-south-1, version 34. Deployment, lookup and both publisher roles were assumed successfully. | Persistent. S3 files and ECR images require separate review. |
| FestiveOps-Cleanup | Created. Dedicated schedule group, expiry role and timer permissions installed. | Persistent. The sale stack owns the temporary schedule. |
| FestiveOps-Sale | DELETE_COMPLETE on 20 December. All 57 resources were deleted after the second run. | Disposable. Automatic expiry remains untested. |
| Two account-wide AWS budgets | Email subscribers and thresholds verified through AWS APIs. | Independent of the lab lifecycle. |

**Spending.** The approved allowance is USD 20 of eligible credits across sessions. The first trial targets less than USD 5. Out-of-pocket spending is not authorized. Account-wide alerts cover USD 1, 5, 10, 15 and 19 before credits and monthly charges above USD 0.01 after credits. [The local guard](infra/spending.py) rejects new launches or tests at USD 15 reported gross cost, any positive monthly net cost, insufficient credits or missing required evidence. Billing can lag. Direct cloud commands bypass the local checks. Recheck costs before resuming.

**Access.** [Bootstrap generation](infra/bootstrap.py) and [execution permissions](infra/execution.py) separate application roles from infrastructure roles. The operator uses a [managed policy template](docs/sale-operator-policy.json) because the combined inline policy size exceeded the IAM user limit. The tracked template has account placeholders. The operator assumes CDK roles. ECS and Scheduler assume their respective runtime roles. Model keys do not belong in the lab.

**Placement.** Initial synthesis produced dummy zones. [The operator](infra/operator.py) now uses the lookup role to find two available Mumbai zones and passes that context into synthesis. A live lookup resolved ap-south-1a and ap-south-1b. Synthesis rejects missing context or subnet mismatches.

**Expiry.** The operator accepts an absolute timestamp up to four hours ahead. This includes build and deployment time. The sale stack creates its timer before dependent resources. At expiry, EventBridge Scheduler requests normal deletion using the immutable stack ID. It repeats every five minutes while the timer remains. The [cleanup role](infra/cleanup.yaml) checks stack name and tags. Scheduler controls the time. Manual teardown removes the timer too. Neither path guarantees immediate deletion. Export logs and measurements first.

## Replay the measured incidents

After the setup above, run the following locally.

```sh
make sale-report
make incident-replay
make timeline
make sale-preview
```

The first command explains possible causes from measurements. The next two import redacted alarm transitions into a restart-safe SQLite timeline and print it again. The preview checks a one-to-two replica change against a recorded snapshot. It has no AWS write path. See [Testing](TESTING.md) for details.

## Project records

| Document | Use it for |
|---|---|
| [Documentation](DOCUMENTATION.md) | Environment, versions, contracts and settings |
| [Flows](FLOW.md) | Runtime, deployment and cleanup paths |
| [Decisions](DECISIONS.md) | Alternatives and tradeoffs |
| [Learning notes](LEARN.md) | Worked traces and debugging |
| [Changelog](CHANGELOG.md) | Dated implementation history |
| [Testing](TESTING.md) | Offline checks and live acceptance instructions |
| [Task ledger](docs/tasks.md) | Contributors, review scope and open evidence |

Codex assisted with implementation, testing, infrastructure review and documentation. The branch reports distinguish observed results, simulations and pending live checks. Keep credentials, personal account data, raw AWS responses and generated assemblies out of Git.
