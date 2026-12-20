<!-- FestiveOps | Project guide | 20 December 2026 -->
# FestiveOps

**Can a gift shop still complete orders when its holiday sale goes wrong?**

FestiveOps is an incident investigation prototype for a synthetic checkout. It combines completed orders, failed requests, response times, service CPU, alarms and independent test purchases. It suggests a diagnosis and checks whether service recovered over fresh measurement windows.

A payment outage can look fast because failed requests return quickly. In one AWS trial, all 1,200 purchases failed while the worst full-minute p95 was 9.3 ms. In a separate slow-payment test, 795 orders succeeded while p95 exceeded 1.5 seconds.

## Try the incident simulator

Download the repository and open [demo/simulator.html](demo/simulator.html) in your browser. No installation, server, API key or AWS account is needed. Choose **Traffic surge** and click **Run simulation**. Adjust load, payment delay and injected errors while it runs. Compare automatic remediation with a dry run or monitoring only. Choose **Slow payment** to approve or reject failover. Export JSON to inspect each simulated minute.

The browser uses a simplified deterministic model. The [AWS replay viewer](demo/index.html) uses recorded measurements. In a separate [live AWS run](docs/branches/aws-remediation-20261220.md), the scheduled worker and Qwen through Groq triggered two checkout scale-ups. Service health recovered under sustained load, although some overlapping incidents remained unfinished.

## Set it up locally

The parcel replay, recorded sale analysis and browser viewer need no AWS account, Docker, model key or database service. Internet is needed only to install dependencies.

### Requirements

- Python 3.12
- uv
- make
- Java 21 and Maven for Java checkout tests and the full Phase 3 check

From the repository root:

~~~sh
uv sync --locked
make replay CASE=parcel-backlog
make replay CASE=parcel-frozen
make check-4
~~~

The backlog case resolves after a bounded worker increase. The frozen case reaches its deadline and escalates. The final command runs offline Python and Java tests and replays saved sale evidence.

### Replay recorded AWS incidents

~~~sh
make sale-report
make incident-replay
make timeline
make sale-preview
~~~

The report summarizes the CloudWatch exports. The replay imports redacted transitions into a local SQLite database under the ignored build directory. Repeating it does not create duplicate entries. The timeline command prints saved history. The policy preview evaluates a recorded one-to-two replica proposal. It has no AWS write path.

To choose a local database path explicitly:

~~~sh
.venv/bin/python -m festiveops.intake --db build/review.sqlite3 replay docs/branches/faults-20261219.json docs/branches/faults-20261220.json
.venv/bin/python -m festiveops.intake --db build/review.sqlite3 timeline
~~~

Open [demo/index.html](demo/index.html) in a browser for the interactive replay of all eight trials. It displays order counts, failures, p95, CPU, observed alarms and recovery windows. It runs without network access. The [108-second video](demo/FestiveOps-demo.mp4) and [submission draft](docs/winter-hacks.md) are also included.

## Optional live model check

The opt-in Strands investigator reads four elapsed measurement windows, requests one bounded telemetry read, validates the diagnosis against measured values and requires an evidence citation. It cannot execute AWS actions. A live provider request can incur usage charges.

Set one provider and its own credential in the shell. The example uses OpenAI:

~~~sh
export LLM_PROVIDER=openai
export LLM_MODEL='your-supported-model-id'
export OPENAI_API_KEY='your-key'
.venv/bin/python -m festiveops.adapters.sale_investigate docs/branches/faults-20261219.json 17:09
~~~

For Gemini, use LLM_PROVIDER=gemini, set LLM_MODEL and GEMINI_API_KEY. For a compatible HTTPS endpoint, use LLM_PROVIDER=compatible, LLM_MODEL, LLM_BASE_URL and LLM_API_KEY. Never commit credentials. Offline tests use a fake model and contact no provider.

## Architecture

~~~mermaid
flowchart TB
  subgraph Core[Provider-neutral incident core]
    C[Typed contracts] --> R[Bounded runner]
    R --> P[Policy checks]
    P --> V[Fresh-window verification]
  end
  subgraph Adapters[Replaceable adapters]
    S[Parcel simulator]
    L[Scripted replay]
    SQL[SQLite intake]
    DD[DynamoDB intake]
    AI[Optional Strands investigator]
  end
  subgraph Lab[Isolated AWS sale lab]
    U[Locust driver] --> ALB[Internal load balancer]
    ALB --> CH[Java checkout]
    CH --> PAY[Synthetic payment]
    CH --> DDB[(Orders table)]
    CW[CloudWatch] --> EXPORT[Redacted evidence]
  end
  S --> R
  L --> R
  EXPORT --> SQL
  EXPORT --> AI
  EXPORT --> P
  CW -. Offline tested template .-> EB[EventBridge and SQS]
  EB -. Client tests .-> DD
~~~

The Python core defines typed observations, proposals, policy decisions and verification. Provider and environment clients live in adapters. The parcel simulator demonstrates deterministic replay. The Java shop is a separate synthetic AWS workload. The AWS worker and actuator were deployed for a bounded trial and removed afterward.

The AWS lab uses CDK and CloudFormation, ECS Fargate, an internal Application Load Balancer, CloudWatch, DynamoDB for synthetic orders and EventBridge Scheduler for expiry. A bounded Locust task generates purchases. Each request carries an idempotency key. Operators start and reset faults manually.

## Earlier AWS trials with manual recovery

Each trial below was run independently. Recovery used a separate run after reset or after returning to baseline. Every recovery passed four complete UTC minutes.

| Trial | Attempts | Completed | Failed | Peak p95 | Peak CPU | Alarm |
|---|---:|---:|---:|---:|---:|---|
| 40-user surge, first | 9,600 | 9,600 | 0 | 192 ms | 30.2% | None |
| Payment outage, first | 1,200 | 0 | 1,200 | 9 ms | 4.1% | Errors |
| 40-user surge, second | 9,600 | 9,600 | 0 | 68 ms | 16.1% | None |
| Payment outage, second | 1,200 | 0 | 1,200 | 8 ms | 3.4% | Errors |
| Slow payment, first | 795 | 795 | 0 | 1,524 ms | 2.4% | Latency |
| Slow payment, second | 795 | 795 | 0 | 1,518 ms | 2.5% | Latency |
| 200-user surge, first | 46,789 | 46,772 | 17 | 1,398 ms | 95.3% | CPU, latency, errors |
| 200-user surge, second | 46,244 | 46,244 | 0 | 606 ms | 68.4% | None |

The first large surge breached all thresholds. The second did not, so repeatable saturation is unproven. Both recoveries passed, with 2,400 successful orders total. The data does not prove that scaling caused recovery. Full detail is in the [trial CSV](docs/branches/trial-results.csv), [19 December export](docs/branches/faults-20261219.json), [20 December export](docs/branches/faults-20261220.json), and [implementation review](docs/implementation-review.md).

The sale stack was deleted after testing. Saved evidence replays locally and does not create AWS resources.

## What is implemented and what remains

| Phase | Implemented | Still to verify |
|---|---|---|
| 1 Foundation | Typed contracts, provider boundaries, bounded runner | Additional model compatibility |
| 2 Replay | Backlog resolves; frozen queue escalates | Persistent state in the core runner |
| 3 AWS lab | Synthetic workload, alarms, eight trials and successful teardown | Scheduled expiry and a repeatable 200-user breach |
| 4 Intake | SQLite replay and live EventBridge, SQS, DynamoDB and operator API | Repeated alarm tracking |
| 5 Diagnosis | Rules and live Strands decisions via Groq | More fault combinations |
| 6 Remediation | Live dry run and automatic checkout scaling | Approval-bound live actuator and recovery after uncertain writes |
| 7 Verification | Three consecutive healthy-window checks | Closing all overlapping incidents after recovery |
| 8 Evaluation | Viewer, video, write-up and measurements | Comparative trials and final submission checks |

## Is this an installable plugin?

The code is organized around replaceable provider and environment adapters. It is currently a prototype application. It has no plugin manifest, host protocol or one-command installer. The typed contracts are in src/festiveops/core/contracts.py and adapter interfaces are in src/festiveops/core/ports.py. To distribute it as a plugin, choose a host protocol, declare supported capabilities and package lifecycle and configuration metadata.

## Repository map

| Location | Purpose |
|---|---|
| src/festiveops/core | Contracts, policy, runner and verification |
| src/festiveops/adapters/simulator | Deterministic parcel simulator |
| src/festiveops/adapters/llm | Provider selection and Strands bindings |
| src/festiveops/adapters/local_intake.py | Restart-safe local SQLite history |
| src/festiveops/adapters/dynamo_intake.py | DynamoDB transactional intake client |
| src/festiveops/adapters/sale_report.py | Rule-based assessment |
| src/festiveops/adapters/sale_policy.py | No-effect scaling preview |
| src/festiveops/adapters/sale_investigate.py | Optional read-only model investigator |
| src/festiveops/intake.py | Validation and replay CLI |
| infra | CDK sale, bootstrap, cleanup and intake templates |
| lab/shop | Synthetic Java checkout and payment |
| lab/load | Bounded Locust driver and CloudWatch metrics |
| environments | Parcel and sale configuration |
| docs/branches | Dated architecture notes and AWS evidence |
| demo | Browser viewer, builder and captioned video |

More details: [Testing](TESTING.md) · [Architecture](FLOW.md) · [Decisions](DECISIONS.md) · [Module reference](DOCUMENTATION.md) · [Debugging notes](LEARN.md) · [Implementation review](docs/implementation-review.md) · [Task ledger](docs/tasks.md)

Codex assisted with implementation, testing, AWS operations and documentation. The reports identify live observations separately from simulations and offline tests.
