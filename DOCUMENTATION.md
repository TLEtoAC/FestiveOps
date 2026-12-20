<!-- Operator record | Phase 1 | Environment inventory and evidence index -->
> **2026-12-20 | Local Phase 4 through Phase 8 update**
> The control assembly takes exact sale outputs and a secret ARN. The execution assembly is opt-in and must be removed separately from the sale environment. See the [current verification runbook](docs/local-acceptance.md). Earlier deployment records describe their original revisions.

# FestiveOps · implementation reference

[Project handoff](README.md) · [Phase 3 status](docs/branches/phase-3.md)

[Branch report](docs/branches/phase-1.md) · [Operator tests](TESTING.md) · [Flow](FLOW.md) · [Debugging](LEARN.md) · [Decisions](DECISIONS.md) · [History](CHANGELOG.md)

The repository includes the Phase 1 package and CDK foundations. Python 3.12.7 runs natively on ARM64 and matches the planned interpreter. GNU Make 3.81 is available for future targets. AWS CLI 2.35.4 was used to inspect the default profile and verify identity in ap-south-1. See below for current configuration.

## Phase 1 implementation · 2026-12-18

Follow [setup and test instructions](TESTING.md). uv 0.14.0 generates uv.lock from pyproject.toml. The lock is generated metadata. Node 24.19.0 runs CDK's jsii process. Make disables the shared jsii cache for restricted workspaces. CI runs the offline gate on Python 3.12 and Node 24.

| Module | Role |
|---|---|
| festiveops.doctor | Reports architecture, versions and credential presence without values |
| festiveops.core.contracts and ports | Pydantic 2.14.4 rejects unknown fields. DecisionProvider returns one read using an absolute monotonic deadline in seconds |
| festiveops.adapters.llm.smoke | Strands 1.70.0 with OpenAI 3.73.0. Responses and Chat Completions bindings, 15 seconds per turn, no automatic OpenAI client retries |
| infra.app | CDK 2.279.0 builds CloudFormation templates offline. boto3 1.45.3 is available for later AWS adapters |
| tests | Core replay, simulated provider streams, template assertions, header, docstring and link checks |

Environment settings are read from the process. The example file is never sourced automatically. Select one provider per run using the table below. There is no write mode or public incident API. Keep credentials outside Git. A new provider must implement the port, validate tool scope and deadlines and pass replay tests before registration.

Run `make synth` to regenerate cdk.out. FESTIVEOPS_STACK_PREFIX defaults to FestiveOps and accepts up to 119 letters, digits or hyphens beginning with a letter. FESTIVEOPS_REPORT_DAYS defaults to 7 days within 1–365. Generated templates and .venv are disposable local output. No cloud cleanup is needed. Templates retain storage on deletion, so future deployments need explicit storage cleanup.

## Phase 1 provider revision · 2026-12-18

Select LLM_PROVIDER and LLM_MODEL in the worker environment. The current executable is the smoke test. The incident worker is future work.

| LLM_PROVIDER | Credential | API contract |
|---|---|---|
| openai | OPENAI_API_KEY | OpenAI Responses streaming with function calls |
| gemini | GEMINI_API_KEY | [Google's OpenAI compatibility API](https://ai.google.dev/gemini-api/docs/openai) with tool signatures |
| compatible | LLM_API_KEY | Operator-controlled LLM_BASE_URL ending at the HTTPS API root, bearer authentication and Chat Completions |

The model must accept required tool choice and respond to a tool result. Chat endpoints must return one choice, function name, ID, JSON argument string and finish reasons tool_calls then stop. If an alias resolves to a different ID, set LLM_RESPONSE_MODEL to the exact expected response ID. Both responses are checked. Do not accept arbitrary response IDs. Names are configuration, never derived from alerts.

The config module selects credentials. The binding module scopes one client to the two smoke turns. For a new native protocol, register a trusted endpoint and credential variable in config.py, implement the matching Strands binding in binding.py and run the same contract tests. No arbitrary module loading or fallback is supported.

Use [operator tests](TESTING.md) and the [AWS checklist](docs/aws-setup.md) before proceeding.

## Phase 2 · 2026-12-18 · Offline replay

From the repository root after the [initial setup](TESTING.md), run `make check-2` or `make replay CASE=parcel-backlog`. Python 3.12's tomllib loads environments/parcel-sim/manifest.toml. The CLI accepts parcel-backlog and parcel-frozen. bootstrap.build checks the trusted registry and rejects inconsistent tool names, units, capacity and invalid windows. No .env settings are needed.

The defaults start with 120 parcels, one arrival and one parcel processed per worker per second. One worker can increase by one up to three. Success requires two consecutive samples strictly below ten, 60 virtual seconds apart. Limits are 12 decisions, 20 reads, two changes and 900 seconds. The policy requires the most recent observation and matching generation. No change is possible after a terminal state.

The JSON output includes mode, provider, case, status, turns, reads, changes, elapsed_seconds, passes and versioned timeline. An ESCALATED incident is a valid replay output. Invalid CLI arguments return nonzero. Add adapters in bootstrap.REGISTRY with scoped read/apply methods, an isolated clock, provider and contract tests. The current objective handles one integer metric. See the [branch report](docs/branches/phase-2.md).

## Phase 3 · 2026-12-18 · Sale lab

[Branch report](docs/branches/phase-3.md) · [AWS setup](docs/aws-setup.md) · [Local and live tests](TESTING.md)

Java 21, Maven 3.9.16, Spring Boot 3.5.11 and AWS SDK for Java DynamoDB 2.31.78 implement the synthetic API. The Docker build uses Maven 3.9.11 and Corretto 21. The driver uses Python 3.12, Locust 2.32.0 and boto3 1.45.3. The build pins direct dependencies. Container base tags and transitive pip dependencies can change.

The adapter profile in environments/sale-lab/lab.toml controls lab sizing and uncalibrated thresholds. Default checkout work is one million checksum iterations. Payment timeout is 3000 ms and the alternate task sleeps 1500 ms. Baseline starts five users and surge starts forty at five users per second for 300 seconds. Driver metrics use complete UTC minutes and LabId. ProbeLatency is milliseconds. ALB TargetResponseTime is seconds. Error alarms use failed count, separate from the error fraction used for acceptance.

Shop selects APP_ROLE at startup. GET /health is local liveness. POST /checkout accepts an Idempotency-Key of 1–128 letters, digits or characters in _ . : - with no body. It returns completed on success, 400 for invalid input or 503 on dependency failure. POST /pay is available only on the payment role. No real order or card data is used.

infra.sale defines the stack. infra.operator runs manual, single-operator experiments. Driver exits and deployment waiters do not prove recovery. The AWS expiry control below handles lab cleanup. Automated incident remediation remains future work.

Phase 3 update · 2026-12-18. Use `npm install --prefix .venv/cdk-cli --ignore-scripts --no-audit --no-fund --save-exact aws-cdk@2.1151.0` to reproduce the local CLI. The operator prefers this binary and otherwise searches PATH. After `make synth-sale`, run `.venv/cdk-cli/node_modules/.bin/cdk list --app cdk.sale.out --no-notices`. The local assembly listed FestiveOps-Sale. See the [preflight notes](docs/aws-setup.md).

## Phase 3 · 2026-12-19 · Infrastructure reference

| Entry point | Inputs and results |
|---|---|
| [Preflight](infra/preflight.py) | Reads credentials through the AWS SDK chain. Returns an independent summary for each API. An omitted Budgets list counts as zero. |
| [Spending checks](infra/spending.py) | Uses decimal USD, UTC dates, two budget definitions, alert thresholds, email subscription presence and enabled credit amounts. A missing read blocks new work. |
| [Bootstrap renderer](infra/bootstrap.py) and [execution grants](infra/execution.py) | The local CLI supplies resource version 34. The renderer emits JSON for an administrator. The configured account already has this stack. |
| [Operator](infra/operator.py) and [sale synthesis](infra/sale.py) | LAB_ACCOUNT, LAB_REGION, LAB_OWNER and LAB_CONFIRM identify the target. Launch also requires LAB_EXPIRES with UTC offset and LAB_BUDGET_REVIEWED=yes. LAB_DELETE must match the full stack ID for early deletion. |
| [Cleanup](infra/cleanup.yaml) | The persistent group trusts Scheduler for that account and group. The workload owns the schedule and supplies the full stack ID. |

The last local checks used Docker Desktop engine 29.6.1, cfn-lint 1.64.0 and cfn-guard 3.4.0. The [test runbook](TESTING.md) separates local validation from paid operations. Keep generated account-bound assemblies, rendered policies, provider settings and cloud transcripts private.

## Phase 3 evidence and later observer components

- [Intake](src/festiveops/intake.py) validates the exact source, account, Region, alarm identifier, service and transition timestamp. The local replay uses redacted identities and a SQLite database under build/. Use one database per immutable export set.
- [Cloud intake stack](infra/intake.py) synthesizes independently. It exports a consumer policy without attaching it. Live deployment, supervision, lease management and redrive remain unverified. The optional poll command receives and acknowledges one trusted delivery after durable intake. It requires a private JSON configuration with account, table and alarms (three exact ARNs). Do not point this at a production queue.
- [Read-only investigator](src/festiveops/adapters/sale_investigate.py) uses the selected provider only on explicit invocation. The [rule-based report](src/festiveops/adapters/sale_report.py) and [policy preview](src/festiveops/adapters/sale_policy.py) need no keys. No live AI or automatic remediation is claimed.
- [Operator commands](TESTING.md) and [Winter Hacks write-up](docs/winter-hacks.md) cover the local demo.

## 20 December · Phase 3 trial CSV and Phase 8 export

[trial-results.csv](docs/branches/trial-results.csv) summarizes each trial and the baseline that followed it. Times are UTC. Each measurement block spans four full minutes. Count columns are sums, p95 is the largest one-minute ALB p95 multiplied by 1,000, and CPU is the highest one-minute service average. Alarm names are joined with a vertical bar. The interval includes transitions from the trial start until the first recovery minute, exclusive. An empty alarm interval is recorded as `none`.

A healthy recovery minute in this CSV requires a heartbeat, a successful probe, at least 100 purchases, zero failures, p95 at most 800 ms and CPU at most 75%. This uses the driver's stricter zero-failure rule. The generic report permits up to 1% failures. See the [implementation review](docs/implementation-review.md) for the Phase 4–7 boundaries and original data links.
