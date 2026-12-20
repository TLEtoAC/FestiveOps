<!-- FestiveOps | Project guide | 20 December 2026 -->
# FestiveOps

**Can customers still check out during a flash sale?** FestiveOps helps on-call engineers and platform teams reproduce checkout failures, investigate them with an LLM, and verify recovery with real purchase attempts. The AWS lab runs a synthetic Java shop. No real customers or payments are involved.

A fast response can hide a broken checkout. In one payment outage trial, all 1,200 purchases failed even though the worst minute had a p95 latency of only 9.3 ms. FestiveOps checks completed orders, failures and an independent test purchase alongside latency and CPU.

## Watch the live AWS demo · 2:49

<a href="https://github.com/TLEtoAC/FestiveOps/raw/refs/heads/main/demo/FestiveOps-live.mp4"><img src="demo/live-preview.jpg" alt="Play the FestiveOps demo showing CloudWatch, Qwen on Groq and automatic ECS scaling" width="800"></a>

**[Watch or download the MP4](demo/FestiveOps-live.mp4)** · [Inspect the 23 captured minutes and incident records](demo/FestiveOps-live.json) · [Open the offline simulator source](demo/simulator.html)

The narrated video follows a five-user baseline and a 140-user surge in Mumbai. It includes English captions and chapters. Waiting periods between measurements are shortened. The dashboard, alarms, model calls and ECS changes were recorded during the test.

## Results from the live demo

On **20 December 2026**, checkout scaled from **one Fargate task to three**. During the last 12 complete minutes under sustained load, all **100,800 purchases succeeded**. Earlier in the same surge, 1,301 purchases failed. The full run matters when assessing the cost of recovery.

| Test or interval (UTC) | Complete minutes | Attempts | Completed | Failed | Highest minute p95 | Peak minute CPU |
|---|---:|---:|---:|---:|---:|---:|
| Five-user baseline, 17:48–17:51 | 4 | 1,200 | 1,200 | 0 | 188 ms | 30.3% |
| **140-user surge, 17:55–18:13** | **19** | **143,802** | **142,501** | **1,301** | **2,809 ms** | **100.0%** |
| ↳ Initial load, 17:55–17:58 | 4 | 24,570 | 24,553 | 17 | 2,809 ms | 100.0% |
| ↳ Transition, 17:59–18:01 | 3 | 18,432 | 17,148 | 1,284 | 2,338 ms | 68.0% |
| ↳ Sustained recovery, 18:02–18:13 | 12 | 100,800 | 100,800 | 0 | 30 ms | 53.8% |

The last three rows partition the surge. Each timestamp marks the start of a complete UTC minute. The driver excludes partial minutes. The table converts the exported p95 values from seconds to milliseconds and reports the highest minute percentile in each interval. These are measurements from one trial.

### What happened during the surge

1. **Detection.** The first complete surge minute recorded 5,190 attempts, a p95 of 2,809 ms and 99.9% CPU. The read-only Qwen diagnosis identified saturation. The checkout latency objective was 800 ms.
2. **Action.** The AWS worker received a proposal to add a checkout replica. Qwen cited high CPU and a healthy payment dependency. Policy checks allowed the change from one to two tasks. A second alarm led to a change from two to three.
3. **Verification.** At 17:59 UTC, 896 purchases failed in one minute. At 18:02–18:05, the four minutes shown in the video, 33,600 purchases succeeded with no failures. All three CloudWatch alarms eventually returned to OK.
4. **Remaining issue.** Four of six incident records were resolved at export. One remained OPEN and another in VERIFY. The second scale-up used an earlier sample, so the trial does not establish whether a third task was needed. The next improvement is to group overlapping alarms by service and recheck the latest evidence before another action.

The [earlier 155-user trial](docs/branches/aws-remediation-20261220.md) and the manual recovery experiments below are separate runs.

## Architecture

~~~mermaid
flowchart TB
  UI["Live dashboard · JavaScript"] --> API["Local Python server · boto3"]
  API -->|Launch a bounded test| LOAD
  API -->|Read metrics| CW
  API -->|Read ECS task counts| SHOP
  API -->|Read signed incident summaries| GW
  API -->|Read-only diagnosis| QW["Qwen on Groq · external model API"]
  subgraph Sale["AWS sale lab · ap-south-1"]
    LOAD["Locust on Fargate"] --> ALB["Internal Application Load Balancer"]
    ALB --> SHOP["Java checkout · ECS Fargate"]
    SHOP --> PAY["Primary or standby payment service"]
    SHOP --> ORDERS[("DynamoDB orders")]
    LOAD -->|Purchase counts and probes| CW["CloudWatch metrics and alarms"]
    ALB -->|p95 latency| CW
    SHOP -->|CPU and memory| CW
  end
  subgraph Intake["AWS incident processing"]
    CW --> EB["EventBridge"] --> QUEUE["SQS"]
    QUEUE -->|Polled each minute| WORK["Investigator Lambda"]
    GW["API Gateway"] --> OP["Operator Lambda"]
    OP --> INCIDENTS[("DynamoDB incidents")]
    WORK <--> INCIDENTS
    WORK -->|Read evidence| CW
    WORK -->|Strands Agents| QW
    QW -->|Typed proposal| POLICY["Python policy checks"]
    POLICY -->|Allowed action| ACT["Separate actuator Lambda"]
    ACT -->|Update desired count| SHOP
    ACT --> RECEIPTS[("DynamoDB action receipts")]
  end
~~~

### How AWS and the model work together

| Layer | Implementation | Responsibility |
|---|---|---|
| Provisioning | AWS CDK for Python, CloudFormation, IAM, EventBridge Scheduler | Create the disposable lab, separate deployment and runtime roles, and schedule sale stack expiry. |
| Traffic and checkout | Locust, Java 21, Amazon ECS on Fargate, internal ALB | Run bounded synthetic purchases with idempotency keys against checkout and payment services. |
| Observability | Amazon CloudWatch | Combine response latency, service utilization, completed and failed attempts, checkout probes and payment dependency health. |
| Alarm intake | Amazon EventBridge, SQS, Lambda, DynamoDB | Buffer alarm transitions, track incident state, and retain evidence across scheduled worker invocations. |
| Investigation | Strands Agents SDK, Groq, `qwen/qwen3.8-27b`, AWS Secrets Manager | Produce a scoped proposal with evidence references and a concise justification. The deployed worker retrieves its provider settings from Secrets Manager. |
| Execution | Python policy, separate Lambda actuator, DynamoDB | Check the proposed target, capacity, service generation, expiry and approval requirements. Use action claims, a lease and a cooldown to limit duplicate changes. |
| Operator access | API Gateway, SigV4, local Python server | Read incident status and model explanations. AWS credentials and provider keys stay out of browser JavaScript. |

**Two different model paths.** The dashboard’s **Analyze last 4 minutes** button requests a read-only diagnosis. The server validates the cited minute against recent CloudWatch samples. The scheduled AWS worker separately evaluates alarm-driven proposals. The deployed mode determines whether it observes, performs a dry run, or executes an allowed change.

**Recovery criteria.** The worker checks readiness and requires three consecutive qualifying one-minute samples. Each needs at least 100 attempts, a passing checkout probe, no more than 1% failures and p95 at or below 800 ms. Missing or stale evidence cannot establish recovery. Checkout scaling is bounded to three tasks. Switching payment traffic requires separate approval.

**Source guide.** Follow the [dashboard server](infra/live.py), [sale infrastructure](infra/sale.py), [alarm intake](infra/intake.py), [worker and actuator](src/festiveops/runtime.py), [decision loop](src/festiveops/adapters/sale_loop.py) and [verification rules](src/festiveops/core/verification.py).

## Choose a demo mode

| Mode | Best for | Requirements |
|---|---|---|
| [Offline simulator](demo/simulator.html) | Adjust load, latency, error rates and capacity. Practice approving or rejecting failover. | Local browser only |
| [AWS replays](demo/index.html) | Explore eight historical trials minute by minute. | Local browser only |
| [Live dashboard](demo/live.html) | Launch tests, inspect CloudWatch and ECS, ask Qwen and export JSON. | Local operator server, deployed AWS lab and Groq settings for model calls |

## Try the incident simulator

Download the repository and open [demo/simulator.html](demo/simulator.html) in your browser. No installation, server, API key or AWS account is needed. Choose **Traffic surge** and click **Run simulation**. Adjust load, payment delay and injected errors while it runs. Compare automatic remediation with a dry run or monitoring only. Choose **Slow payment** to approve or reject failover. Export JSON to inspect each simulated minute.

The browser uses a simplified deterministic model. It makes no AWS or model calls.

## Run the live AWS dashboard

For an operator session, follow [AWS setup](docs/aws-setup.md) and the [scoped intake deployment guide](docs/local-acceptance.md). Start the owned sale lab and optionally deploy intake in the intended mode. Keep the same exported `LAB_ACCOUNT`, `LAB_REGION`, `LAB_OWNER` and `LAB_CONFIRM` values used by the operator. Export the Groq settings from your trusted local environment, including `LLM_API_KEY`, `LLM_PROVIDER=compatible`, `LLM_MODEL=qwen/qwen3.8-27b` and `LLM_BASE_URL=https://api.groq.com/openai/v1/`.

```sh
.venv/bin/python -m infra.live
```

Open the local dashboard at `http://127.0.0.1:8194/`. Keep the server private on a trusted machine. It uses the operator’s AWS session and has no separate user authentication. The page refreshes every 15 seconds. CloudWatch may lag and the chart omits partial minutes. **Analyze last 4 minutes** sends four recent, consecutive samples to Groq for a read-only diagnosis. The separate AWS worker uses its Secrets Manager configuration. In execute mode, that worker can apply policy-approved actions without a dashboard click. Payment failover still needs the independent signed approval process.

**Start AWS test** incurs charges after confirmation. The baseline runs for five minutes. Surge, slow payment and payment outage run for twenty minutes and need at least five additional minutes before expiry. Closing the page does not stop a task. Export the JSON evidence before teardown. Wait for the driver to stop and remove intake before resetting services or deleting the sale lab. After a fault or capacity change, reset before the next trial. Follow the cleanup instructions in the deployment guide. The dashboard does not deploy or delete stacks.

## Set it up locally

The parcel replay, recorded sale analysis and browser viewer need no AWS account, Docker, model key or database service. Internet is needed only to install dependencies.

### Requirements

- Python 3.12
- uv
- make
- Java 21 and Maven for Java checkout tests and the full Phase 3 check

Run these commands from the repository root.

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

Use the following commands to choose a local database path.

~~~sh
.venv/bin/python -m festiveops.intake --db build/review.sqlite3 replay docs/branches/faults-20261219.json docs/branches/faults-20261220.json
.venv/bin/python -m festiveops.intake --db build/review.sqlite3 timeline
~~~

Open [demo/index.html](demo/index.html) in a browser for the interactive replay of all eight trials. It displays order counts, failures, p95, CPU, observed alarms and recovery windows. It runs without network access. The [108-second video](demo/FestiveOps-demo.mp4) and [submission draft](docs/winter-hacks.md) are also included.

## Optional live model check

The opt-in Strands investigator reads four elapsed measurement windows, requests one bounded telemetry read, validates the diagnosis against measured values and requires an evidence citation. It cannot execute AWS actions. A live provider request can incur usage charges.

Set one provider and its own credential in the shell. This example uses OpenAI.

~~~sh
export LLM_PROVIDER=openai
export LLM_MODEL='your-supported-model-id'
export OPENAI_API_KEY='your-key'
.venv/bin/python -m festiveops.adapters.sale_investigate docs/branches/faults-20261219.json 17:09
~~~

For Gemini, use LLM_PROVIDER=gemini, set LLM_MODEL and GEMINI_API_KEY. For a compatible HTTPS endpoint, use LLM_PROVIDER=compatible, LLM_MODEL, LLM_BASE_URL and LLM_API_KEY. Never commit credentials. Offline tests use a fake model and contact no provider.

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
| demo | Simulator, live dashboard, AWS replays, exported evidence and videos |

Further reading · [Testing](TESTING.md) · [Architecture](FLOW.md) · [Decisions](DECISIONS.md) · [Module reference](DOCUMENTATION.md) · [Debugging notes](LEARN.md) · [Implementation review](docs/implementation-review.md) · [Task ledger](docs/tasks.md)

Codex assisted with implementation, testing, AWS operations and documentation. The reports identify live observations separately from simulations and offline tests.
