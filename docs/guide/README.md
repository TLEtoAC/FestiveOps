<!-- Phase 3 | Repository guide | 9b82f2e | 19 December 2026 -->

# FestiveOps project guide

A seller sees orders slow down during a festival sale. Is checkout overloaded, is payment offline, or is payment simply taking longer? Adding checkout capacity could help the first problem and leave the other two unchanged. FestiveOps explores how to tell the difference and how to prove that customers can buy again.

> As of 19 December 2026, the local incident simulator works. The AWS sale experiment is paused before live acceptance. A human still operates the lab.

![Three separate paths through the project. Only the first has completed an incident end to end.](overview.png)

### What the team has built

|Milestone|Evidence and limits|
|---|---|
|Phase 1|Python package, model interface tests and storage templates. Two live Gemini attempts timed out. The operator deferred the live check.|
|Phase 2|A virtual parcel queue demonstrates one successful recovery and one escalation. Both use scripted decisions.|
|Phase 3|Java shop, Python traffic generator, AWS templates and operator controls. The last inspection found two setup stacks and no sale workload.|
|Phases 4 to 8|Planned work connects alarms to investigation, controlled changes and independent verification.|

### How to read this guide

Start with the parcel example, then follow one checkout and its AWS infrastructure. The final sections explain experiments, cleanup, local reproduction and the roadmap. AWS status comes from the recorded handoff at commit 9b82f2e. It is a dated snapshot.

## How the incident loop works

Imagine a packing station with 120 parcels waiting. One arrives every second and one worker packs one per second. The queue stays at 120 until something changes. The scripted provider asks to increase the pool from one worker to two. The extra worker drains one waiting parcel per second.

![The runner controls the clock and the final verdict. A denied proposal ends the incident in escalation.](decision.png)

### Two runs with the same decision

|Virtual time|What the runner observes|
|---|---|
|0 seconds|Read obs-1 records 120. The proposal cites obs-1 and the current generation. Applying it changes capacity to two and advances the generation.|
|60 seconds|The normal queue has 60 left. The frozen queue deliberately stays at 120 even though capacity changed.|
|120 seconds|The normal queue reaches zero. This is the first reading strictly below ten. One good reading cannot close the incident.|
|180 seconds|Zero again. The normal run finishes RESOLVED after four reads and one change.|
|900 seconds|The frozen run ends ESCALATED with 16 reads, one change and zero passes. The command succeeds because escalation was expected.|

### Why the second case matters

A service can accept a change and still leave customers waiting. Verification samples every 60 virtual seconds without consulting the provider. A gap, repeated sample ID, wrong unit or reading of ten or more breaks the streak. The runner keeps measuring until success or a stop condition.

## Who can decide and act

The core is ordinary Python. A port is a small interface describing what the runner needs. An adapter supplies that behaviour for one environment. The current simulator supplies a clock, a reader, a worker control and scripted decisions. It runs without AWS or a model key.

|Component|Responsibility|
|---|---|
|Configuration|bootstrap.py reads the parcel TOML file and selects a trusted factory. Pydantic validates fields and rejects inconsistent tools, capacity, units or timing.|
|Decision provider|Receives observations and evidence IDs. It can request a permitted read or propose a change. A proposal alone has no effect.|
|Policy|Checks the target, action, current timestamp, unit and latest evidence. The generation is a revision number that prevents reuse of a decision after capacity changes.|
|Actuator|Applies exactly one extra worker, up to three. It checks scope and freshness again. A failed application escalates without an automatic retry.|
|Runner and store|Each transition writes a versioned checkpoint and timeline event together. The in-memory store rejects stale versions. Ending the process loses this state.|
|Limits|At most 12 decisions, 20 reads, two changes and 900 virtual seconds. The current verification path keeps sampling after one change. A limit of two does not force a second attempt.|

### Where the language model fits

The separate Strands smoke test checks whether a provider can use a tool reliably. The operator selects OpenAI Responses, Gemini through its compatibility API, or a configured HTTPS Chat Completions endpoint. The binding checks model identity and rejects conflicting settings.

The first response must request exactly one sample with empty arguments. Only then does the program generate a random value. The second response must return that value without another tool call. Each turn has 15 seconds. There is no automatic provider switch.

> Passing this exchange would prove basic tool communication. The smoke test has no incident history, deployment role or permission to fix the shop.

## One checkout from start to finish

The sale lab uses synthetic orders. A Python Locust task plays the buyers. One Java 21 Spring Boot image runs in two roles selected by APP_ROLE. Checkout coordinates each order. Payment simulates approval without cards, money or a payment database.

![After payment approves, checkout writes to the same table it read in step 1. Standby receives no orders.](orders.png)

### What happens when a buyer retries

The driver sends a bodyless POST /checkout with a fresh Idempotency-Key. This key is a receipt number. It must contain 1 to 128 letters, digits or characters from _ . : - . A missing or invalid key returns HTTP 400. The normal driver uses a UUID and does not retry or follow redirects.

Checkout reads DynamoDB with a consistent lookup. For a new key it runs one million checksum iterations to simulate CPU work, calls primary payment, then stores orderId and checksum only if that order does not exist. A duplicate returns the same HTTP 200 completed response.

If two requests arrive together, both can reach payment. Only one insert wins. The other catches the conditional failure and also reports success. This protects the order row. A real payment processor would need its own duplicate protection.

### How a failure appears

Payment has a 3 second timeout. A dependency error or interruption can produce HTTP 503. The buyer times out after 5 seconds. GET /health checks only the local process, so the load balancer can report a healthy target while real checkout attempts fail.

## AWS setup and ownership

A stack is a group of resources that CloudFormation manages together. The project keeps deployment tools and cleanup permissions outside the disposable experiment so that they can survive its deletion. The last recorded AWS inspection was in Mumbai, ap-south-1.

|Resource and state|Why it exists and how FestiveOps uses it|
|---|---|
|AWS CDK and CloudFormation|Python CDK turns the design into templates and an asset list. This is called synthesis. Only deployment asks CloudFormation to create resources. A successful synthesis cannot prove a working deployment.|
|CDKToolkit • created|The customised bootstrap stack prepares a place to upload assets and roles to publish, look up and deploy them. The recorded bootstrap version is 34.|
|Amazon S3 and ECR • setup|S3 stages files and templates. Elastic Container Registry stores the shop and load images for Fargate to pull. Both stores were empty at the last check. Future uploads can outlive the sale stack.|
|SSM Parameter Store|The parameter /cdk-bootstrap/hnb659fds/version records the bootstrap version. Preflight reads it to check compatibility.|
|IAM and STS|Identity and Access Management defines permitted actions. Security Token Service identifies the caller and grants temporary role sessions. The operator compares the actual account with the intended account before acting.|
|FestiveOps-Cleanup • created|Holds a dedicated EventBridge Scheduler group, an expiry role and permissions for timer management. The group existed with no active lab timer.|
|AWS Budgets and Billing • checked|FestiveOps-Credits20 tracks gross account costs. FestiveOps-NetCharges tracks monthly net costs. Billing supplies eligible credit data for the local guard. The code queries these APIs in us-east-1 while the lab stays in Mumbai.|
|Service Quotas|Preflight reads the regional Fargate On-Demand vCPU limit. A quota is a ceiling. It says nothing about available credit or actual application health.|

### Two earlier templates have a different purpose

infra/app.py also generates FestiveOps-Control and FestiveOps-Workload offline. They define a private encrypted S3 reports bucket with HTTPS and seven-day object expiry by default, and an encrypted ECR repository with immutable tags and scanning on push. Both have retention policies. The handoff reports neither as a deployed stack.

## Inside the proposed sale stack

FestiveOps-Sale was absent at the last inspection. The following resources describe what infra/sale.py would create. The stack outputs identify the exact services, task revisions, network settings, alarms and log group for the operator.

|Resource|What it does in this lab|
|---|---|
|Amazon VPC|A dedicated network separates the lab. The lookup role asks EC2 for two available zones. The recorded pair was ap-south-1a and ap-south-1b. The template checks subnet placement against that lookup.|
|Subnets and routes|Two public subnets use internet gateway routing. Fargate tasks receive public IPs for outbound access without a NAT gateway. The load balancer stays internal. Two zones do not imply two copies of every service.|
|Security groups|Four sets of traffic rules allow driver to balancer on 80, balancer to checkout on 8080 and checkout to payment on 8080. Tasks also allow outbound TCP 443 to any IPv4 address for image pulls and APIs.|
|Application Load Balancer|An internal HTTP listener sends traffic to a checkout target group. It polls /health and measures target response time. The operator expects exactly one healthy target before a trial.|
|Amazon ECS and Fargate|ECS manages a cluster and keeps services at their desired task counts. Fargate runs the containers without a project-managed server fleet. Each task requests 512 CPU units and 1,024 MiB of memory.|
|Five task definitions|Checkout, normal primary, alternate delayed payment, standby and driver are recipes. Three services normally run one task each. The alternate replaces the primary recipe for a test. The driver runs once per trial.|
|Service Connect and Cloud Map|Cloud Map provides the service namespace. ECS Service Connect lets checkout address primary by name at http://primary:8080. Standby is registered separately. Checkout has no automatic route to it.|
|DynamoDB|An on-demand table stores synthetic orders by orderId. Checkout needs only GetItem and PutItem. The table is marked for deletion with the lab.|
|CloudWatch|A shared log group separates streams by container and retains logs for three days while present. Metrics and three alarms measure latency, CPU and failures. Export evidence before deleting the stack.|

## Who has permission to do what

Deployment and application code need different privileges. For example, checkout needs to record an order. It has no reason to change the number of payment tasks. The project separates those responsibilities using IAM roles and policies.

|Identity|Authority and reason|
|---|---|
|Operator|Checks identity, assumes scoped CDK roles and can request sale deletion. A separate seven-action policy covers listing and describing tasks, reading services, updating checkout or primary, starting the driver, passing its roles and reading target health.|
|Lookup and publishers|The lookup role reads zone and stack information. The file publisher uploads to S3. The image publisher uploads to ECR. Each job uses its own credentials.|
|Deployment role|Submits and manages the sale stack change set. It can pass the infrastructure execution role to CloudFormation. Passing a role lets a service use that role for its assigned work.|
|CloudFormation execution role|Creates the permitted lab resources. Its IAM grants constrain role creation and passing. The cleanup stack adds the ability to manage the named timer and pass its expiry role to Scheduler.|
|ECS execution roles|Let the ECS infrastructure retrieve images and write container logs. These credentials serve task startup and logging.|
|ECS task roles|Serve code inside containers. Checkout reads and writes its order table. Driver can publish metrics to FestiveOps/FestiveOps-Sale. Payment has no order-table grant.|
|Expiry role|Only Scheduler for the designated account and group may assume it. Its deletion permission requires the sale stack name, matching purpose and cleanup tags, and present owner and expiry tags.|

### Why a boundary matters

A permissions boundary caps what a role can receive. It grants nothing by itself. The live-target template applied the boundary to ten roles, one task and one execution role per definition. The execution policy also permits service-linked roles for ECS and load balancing. The deployment circuit breaker can roll back a failing ECS rollout, so the operator checks the actual revision and counts after waiting.

> Recorded IAM simulations allowed intended operations and denied standby changes and unrelated role passing. The operator policy alone lacks the CloudWatch metric, alarm-history and log reads needed for acceptance. Confirm those separately before launch.

## How to tell the faults apart

The following are predictions to test on Fargate. None of the three fault signatures has been calibrated there. Every run lasts 300 seconds and ramps up at five users per second. A user aims for one purchase per second when responses are fast enough.

|Trial|Change and expected evidence|
|---|---|
|Baseline|Use five buyers and normal payment. Establish healthy target count, actual task revisions, successful orders and response times before introducing a fault.|
|surge|Raise demand to 40 buyers. Rising checkout CPU alongside high latency would support saturation. Compare throughput and failed orders with baseline.|
|payment-down|Set the primary desired count to zero. Look for failed probes, 503 responses and payment dependency warnings while checkout itself can still answer /health.|
|slow-payment|Switch primary to the alternate definition. It waits 1,500 ms, longer than the 800 ms objective but shorter than the 3,000 ms timeout. Orders may succeed slowly with modest checkout CPU.|

### What the three alarms actually measure

For one 60-second period, the latency alarm fires above 0.8 seconds of ALB target p95, the checkout CPU alarm above 75%, and the error alarm above zero Failed events. Missing data stays missing. These alarms have no incident worker attached.

The 95th percentile, or p95, describes the slower end of the response distribution. Around 95 out of 100 responses finish in that time or less. The load balancer reports seconds. ProbeLatency measures a separate end-to-end purchase in milliseconds.

### How the driver counts buyers

Locust records each outcome in the UTC minute when it finishes. The driver skips the opening minute and publishes only closed, adjacent minutes. It sends Attempted, Completed, Failed and Heartbeat with the LabId dimension. A separate purchase around the middle of a minute supplies ProbeSuccess and ProbeLatency when available.

> Attempted equals Completed plus Failed. A probe never increases those customer counts. A heartbeat shows that the driver reported data. It cannot establish that an order succeeded.

## How to prove a recovery

A successful driver exit, a stable service and a healthy checkout are different observations. For the baseline, collect at least three complete healthy minutes and compare the same time intervals across the driver, ECS and load balancer.

|Check|What counts as evidence|
|---|---|
|Driver exit|For baseline, every published minute needs at least one completion, zero failures and a successful probe. The driver also rejects a run with no attempts. Fault trials allow unhealthy outcomes.|
|Runbook acceptance|Each healthy minute needs at least 100 attempts, consistent totals, a heartbeat, a successful probe, target p95 at or below 800 ms and a failed fraction at or below 1%. Divide Failed by Attempted only when traffic exists.|
|Example A|20 attempts and 20 completions with a successful probe can satisfy the driver. The minute misses the runbook volume requirement even at 400 ms p95.|
|Example B|199 completions and one failure out of 200 gives 0.5% failures. At 650 ms p95 with heartbeat and a good probe, this meets the minute thresholds. The Failed alarm still trips and the baseline driver rejects it.|

### What to collect for each experiment

Record UTC start and end, the profile digest, task counts and revisions, healthy targets, p95 with units, CPU, all customer totals, probe data, alarm transitions and relevant redacted log lines. Label missing evidence explicitly. Keep fault names and operator metadata out of future model inputs so the diagnosis is independent.

Run each fault twice in isolation. After every trial, restore normal primary and one checkout task, wait for stability, confirm actual revisions and measure healthy orders again. A reset changes configuration. Only new customer measurements establish recovery.

### When the evidence disagrees

High latency alone cannot distinguish slow payment from CPU pressure. Check the payment revision and logs alongside checkout CPU. If the probe fails while /health passes, inspect payment and DynamoDB before treating checkout as healthy. Report an inconclusive trial when the signals are incomplete.

## From launch to cleanup

The operator is designed for one person running one trial at a time. The recorded deployment was paused before the workload existed. This sequence describes an authorised future session.

![The sale stack owns its timer. The separate cleanup stack supplies the permissions.](deploy.png)

### Before any new work

The operator checks LAB_ACCOUNT against STS, LAB_REGION, LAB_OWNER and LAB_CONFIRM. Launch requires LAB_BUDGET_REVIEWED=yes and an absolute LAB_EXPIRES with a time zone, at most four hours ahead including build time. It refuses to adopt an existing stack.

The approved project allowance is USD 20 in eligible credits across sessions, with a first trial target below USD 5. Gross spending alerts cover USD 1, 5, 10, 15 and 19. A monthly net alert covers charges above USD 0.01. Subscription settings were checked. Inbox delivery remains untested.

The local guard blocks launch, baseline and injection at USD 15 gross, any positive monthly net spend, missing evidence or insufficient enabled USD credits valid beyond four hours. Reset and deletion remain available. Billing can lag and alerts cannot enforce a hard cap.

### Stopping safely

The operator rejects overlapping drivers and mismatched profiles for trials. It reserves the run time plus five minutes before expiry. Export evidence early. Manual deletion requires LAB_DELETE to match the full stack ID. Scheduler begins requesting deletion at expiry and repeats every five minutes while the timer exists.

The stack creates its timer first and removes it last. Confirm deletion and check for residual tasks, load balancer, timer, stored assets and charges. The order table and log group are disposable. Setup stacks and budgets remain. Live timer deletion is unproven.

## How to reproduce the local evidence

These commands run from the repository root with uv and Python 3.12. Installation may download packages. The two replay commands use a virtual clock and require neither AWS credentials nor model access.

`uv sync --locked`

`uv run --frozen python -m festiveops.bootstrap parcel-backlog`

`uv run --frozen python -m festiveops.bootstrap parcel-frozen`

Read mode and provider first. They should say replay and scripted. Compare status, reads, changes, elapsed_seconds and passes with the worked example. The timeline links each observation and proposal to a checkpoint version.

### Local checks for developers

`uv run --frozen python -m infra.app`

`uv run --frozen python -m infra.sale`

`uv run --frozen python -m pytest -q`

`mvn -B -ntp -f lab/shop/pom.xml test`

CDK synthesis needs Node.js. The GitHub Actions workflow uses Node 24, Python 3.12 and Corretto 21 on Ubuntu. The cumulative make check-3 target synthesises both designs, runs Python tests and both replays, then packages the Maven shop. Its default Python path assumes a Unix virtual environment.

|Test family|What it establishes|
|---|---|
|Python core|Decision validation, stale versions, time budgets, provider streams and the two simulator outcomes.|
|Infrastructure|Offline template, cost control, task boundary, operator scope, zone and cleanup assertions. Some checks require the pinned local CDK CLI.|
|Shop and load|Java tests exercise role isolation, duplicates and dependency failures. Python tests check target validation and minute accounting.|
|Recorded handoff|109 Python and six Java tests passed in the reported environment. Four bootstrap and three cleanup Guard checks passed. Lint flagged two zone literals and one redundant dependency.|

The handoff also records local builds of both Linux amd64 images. Hosted CI, a live provider exchange, real task placement, baseline and six trials, and verified teardown are separate evidence. See TESTING.md for prerequisites and the live gate.

## How the planned worker would connect

This is the roadmap for Phases 4 through 8. Today the simulator and shop are separate. EventBridge Scheduler handles expiry in the infrastructure design. The alarm routing rule shown below belongs to future development.

![Proposed incident path. A rejected change or unavailable provider should lead to escalation.](future.png)

### Phase 4 makes alerts durable

A CloudWatch state change would reach an EventBridge rule and a standard Amazon SQS queue. A Fargate worker would identify the alarm and transition time, reject stale events, and save the incident and timeline in a DynamoDB transaction before acknowledging delivery. Redelivery after a crash could then be recognised safely.

Separate dead-letter queues would preserve undeliverable events and failed processing attempts. Expiring ownership records and increasing tokens would prevent a replaced worker from acting late. API Gateway and Lambda would expose signed operator requests and timeline access.

### Phases 5 and 6 separate investigation from permission

An observation-only worker would gather sanitised evidence through Strands. Secrets Manager would supply the selected provider credential to that worker. The plan does not establish Amazon Bedrock as the model host. A separate Lambda actuator would apply only policy-approved changes within scope and budget.

### Phases 7 and 8 test the full claim

Fresh outcomes would drive verification, replanning, compensation or escalation. Redacted S3 reports would preserve the evidence. The final evaluation would compare baselines and agent trials and run both environments through the same core. The first gate remains a repeatable live sale experiment and verified cleanup.

## Where to find the evidence

Use the repository paths below when preparing a report or explaining a design choice. Read the latest dated status before relying on an older phase note. The master plan describes intent. The source and recorded results establish what currently works.

|Question|Start here|
|---|---|
|What is complete?|README.md and docs/branches/phase-3.md give the pause point and latest recorded cloud inspection. CHANGELOG.md and docs/tasks.md trace the work and open reviews.|
|Why this design?|DECISIONS.md records the provider revision, deterministic replay, disposable lab, deployment roles and cost controls. LEARN.md walks through debugging examples.|
|How does a run start?|src/festiveops/bootstrap.py selects the simulator. environments/parcel-sim/manifest.toml supplies its objective. core/runner.py, policy.py and verification.py under src/festiveops define the rules.|
|What does AI do?|src/festiveops/adapters/llm contains config.py, binding.py and smoke.py. docs/branches/phase-1.md records timeouts. docs/branches/phase-2.md records scripted acceptance.|
|How do orders work?|lab/shop contains the Maven app and tests. Read Checkout.java, CheckoutConfig.java and Payment.java together. lab/load/driver.py and metrics.py explain the buyer and probe.|
|Where is AWS defined?|infra/app.py holds early templates. infra/sale.py and environments/sale-lab/lab.toml define topology and sizing. infra/operator.py controls experiments.|
|What limits access?|infra/bootstrap.py, execution.py, cleanup.yaml and both .guard files describe permissions and template checks. docs/sale-operator-policy.json and docs/budget-setup-policy.json describe distinct operator tasks.|
|Where are the checks?|infra/preflight.py and spending.py handle readiness and cost. docs/aws-setup.md and TESTING.md describe checks. tests/ and the Java tests hold executable examples.|
|Where do I go deeper?|DOCUMENTATION.md lists settings and contracts. FLOW.md contains editable Mermaid flows. FestiveOps-Master-Implementation-Plan.md describes future phases and evaluation.|

### The main conclusion

FestiveOps already demonstrates how to reject unsafe changes and verify a simulated recovery. The next proof is whether live shop measurements consistently distinguish overload, missing payment and slow payment before any automated response is connected.

### Windows verification note

On 19 December 2026 the local review reproduced both parcel outcomes and passed all six Java tests. The first Python run passed 108 tests and skipped the bootstrap template check. After installing the pinned CDK CLI, that check failed with WinError 2 because infra/bootstrap.py invokes the extensionless launcher. The same test passed separately when a temporary process wrapper selected cdk.cmd. The repository code is unchanged. The live deployment path in infra/operator.py also selects the extensionless launcher and remains untested on Windows.
