<!-- Phase 3 live results and Phases 4–8 implementation review | 20 December 2026 -->
# FestiveOps · What shipped for Winter Hacks

**Review date: 20 December 2026.** The sale lab ran on AWS. The demo replays those measurements locally. Operators stopped the faults or ended the extra traffic. The application did not independently repair a live AWS service.

[Watch the captioned demo](../demo/FestiveOps-demo.mp4) · [Open the viewer locally](../demo/index.html) · [Download trial results](branches/trial-results.csv) · [Read the original plan](../FestiveOps-Master-Implementation-Plan.md)

## What changed in the last push

The branch is `phase-3/monitoring`. The last push added two commits beyond the Phase 3 merge. The original eight-phase plan remains the reference for full acceptance.

| Commit | Work included |
|---|---|
| `1d9f591` | First AWS deployment, timer timestamp fix, minimum traffic and consecutive-minute checks, targeted resets, six trials, first manual teardown and monitoring policy draft. |
| `1bafdab` | Second deployment, Mumbai deregistration fix, 200-user calibration, two more trials, durable intake, observation tools, policy preview, tests, CI commands, dashboard, video and write-up. This commit changed 33 files. |

### Live AWS work

1. **Checked costs and identity.** The project operator checked credits, gross and net budget readings, and email alerts before each deployment or traffic run. These are safeguards against overspending. Billing data can lag. The preflight reading of USD 0.491 gross and USD 0 net preceded the second deployment and does not establish its final cost.
2. **Fixed deletion.** The first teardown needed manual deregistration of five ECS task definitions. The updated [execution policy](../infra/execution.py) gives just the deregistration action resource-wide scope in Mumbai. This also covers other Mumbai task definitions when this role is used. IAM simulation allowed Mumbai and denied the US East control. The operator retained its previous permission scope.
3. **Redeployed the synthetic shop.** [CloudFormation and ECS snapshot](branches/deployment-20261220.json) records one task each for checkout, primary payment and standby payment, plus one healthy checkout target. The earlier snapshot state describes startup. The timer targeted the replacement stack ID and was enabled before dependent resources. No customer data or real payment processor was involved.
4. **Ran the same five-user baseline before and after increased traffic.** A Locust task ramped to 200 users at five per second. Each five-minute run yielded four complete UTC minutes, excluding partial start and end periods. Per-minute counters, CPU, target latency and alarm transitions came from CloudWatch. Independent probes are outside customer counts.
5. **Shut down early.** CloudFormation deleted all 57 sale resources without manual task deregistration. Separate reads found no lab cluster, load balancer, network interfaces, VPC, orders table, logs or schedule. The reusable bootstrap, cleanup infrastructure, billing alerts and stored build assets remained. The timer did not fire because we ended the run early.

### What the measurements mean

| Experiment | First run | Second run | Finding |
|---|---|---|---|
| 40 users | 9,600 completed, 0 failed | 9,600 completed, 0 failed | Neither run breached the thresholds. |
| Primary stopped | 1,200 failed, 0 completed | 1,200 failed, 0 completed | Error alarms fired twice despite p95 below 10 ms. |
| 1.5-second payment delay | 795 completed, 1,524 ms peak p95 | 795 completed, 1,518 ms peak p95 | Both runs triggered latency alarms with zero failed orders. |
| 200 users | 46,772 completed, 17 failed, 95.3% CPU, 1,398 ms p95 | 46,244 completed, 0 failed, 68.4% CPU, 606 ms p95 | Only the first run triggered CPU, latency and error alarms. The overload was transient. |

All eight separate recovery runs recorded four healthy minutes each, with **9,600 total successful purchases and zero failures**. CPU and latency figures are the highest one-minute averages and p95s respectively. The first 200-user run improved before traffic ended. A fresh five-user baseline does not prove that scaling fixed an incident under sustained load.

The [trial CSV](branches/trial-results.csv) lists alarm transitions from the first measured trial minute up to the first recovery minute. The [19 December](branches/faults-20261219.json) and [20 December](branches/faults-20261220.json) exports also include other transitions. For example, startup at 03:45 UTC on 20 December recorded about 2.38 seconds p95. The following four full baseline minutes peaked at 16.9 ms. The alarm history records a separate latency alarm at 03:48:57. Alarm arrival time can differ from the affected measurement period.

## What the later phases actually do

| Phase | Implemented and checked | Remaining acceptance work |
|---|---|---|
| 1–2 · Foundations | Existing typed decision contracts, provider adapters and parcel simulator. The backlog replay resolved and the frozen queue escalated. | Live Astra exchange remains unverified. |
| 3 · Lab | Two live deployments, eight trials and manual recovery measurements. The second teardown succeeded normally. | Reproduce the same saturation breach twice, verify timer-triggered deletion and inspect distribution across multiple checkout replicas. |
| 4 · Intake | [Validation and CLI](../src/festiveops/intake.py), [SQLite](../src/festiveops/adapters/local_intake.py), [DynamoDB transactions](../src/festiveops/adapters/dynamo_intake.py) and [EventBridge/SQS template](../infra/intake.py). Local restart and concurrent duplicate tests passed. DynamoDB tests used a substitute client. | Deploy and test the AWS ingestion stack, exercise real queue redelivery, run a continuously supervised worker with leases and fencing, and expose an authenticated operator API. |
| 5 · Diagnosis | [Rules](../src/festiveops/adapters/sale_report.py) analyze symptoms without trial labels. The optional [Strands investigator](../src/festiveops/adapters/sale_investigate.py) accepts four numeric windows, requests one read and checks the evidence citation. Provider responses were simulated in tests. | Verify the configured live model, attach live telemetry reads, dependency discovery and historical lookup. No live model supported the dashboard diagnoses. |
| 6 · Policy | [Checkout preview](../src/festiveops/adapters/sale_policy.py) checks recorded saturation, rollout, headroom and capacity constraints. The one-to-two proposal passed for review. Four replicas were denied. | Live revalidation, durable approval, reservation, stop control, isolated actuator, action receipts and reconciliation after an uncertain write. No AWS action can be run through this preview. |
| 7 · Verification | The report checks three consecutive healthy minutes. The local transition replay asks for fresh samples after an OK event. Missing data can leave a finding unresolved. | Prove recovery while demand remains high, replan or compensate on failure and show the same installed engine operating both environments end to end. |
| 8 · Evaluation | [Interactive viewer](../demo/index.html), [108-second silent captioned video](../demo/FestiveOps-demo.mp4), [submission draft](winter-hacks.md), measured exports and expanded CI configuration. | Matched trials of monitoring, fixed rules and the agent, signed-out link checks, video hosting, submission and final review. |

## What was cut for speed, and why

- **Replayed exports instead of keeping a permanent control plane online.** This lets judges use the exact data without an AWS account and avoids leaving paid infrastructure active. The SQS consumer can process a single message. It is not a deployed always-on incident service.
- **Used deterministic advice in the demo.** A live model exchange was still unverified. The dashboard can reproduce every chart and suggestion without a key or remote call.
- **Kept changes operator-controlled.** Approvals, stale-state rejection and crash-safe dispatch need to work together before autonomous writes are appropriate. We left the proposed change visible and non-executable.
- **Used two trials per traffic setting.** That was enough to show variability. The original comparative study needs at least three repetitions per mode and scenario. No claim of faster recovery versus an alternative is supported.
- **Limited the UI to the evidence reviewers need.** Multi-user administration, notifications and additional dashboards were outside the narrow demo. Budget checks, scoped roles, fault isolation, reset and evidence export stayed in place.

## Where to resume

Start with a supervised duplicate delivery through the real AWS intake path and a restart between durable commit and SQS acknowledgement. Then verify one read-only provider exchange against the saved surge. Before live scaling, add explicit approval tied to a fresh service generation, a stop control and action reconciliation. Repeat the same traffic profile with demand held constant through verification.

See [offline reproduction steps](../TESTING.md), [the task ledger](tasks.md) and [the measured deployment log](branches/phase-3.md). Replaying the demo needs no redeployment.
