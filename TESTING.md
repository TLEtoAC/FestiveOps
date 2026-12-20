<!-- Operator record | Phase 1 | Preflight checks before any deployment -->
> **2026-12-20 | Local Phase 4 through Phase 8 update**
> Run `uv run --locked python -m infra.local_checks` for the cumulative offline gate. Docker image builds, live smoke tests and AWS trials are separate. See the [current verification runbook](docs/local-acceptance.md). Earlier deployment records describe their original revisions.

# FestiveOps verification runbook

[Current handoff](README.md) · [Phase 3 evidence](docs/branches/phase-3.md)

## Phase 1 prerequisites

Run from the repository root on the intended development machine. These commands inspect local tools and AWS identity. They do not deploy a stack.

```sh
git status -sb
python3 --version
uname -m
make --version
aws --version
aws configure list-profiles
aws configure get region
aws sts get-caller-identity
```

1. Confirm the intended branch (currently `phase-3/sale-lab`) and Python is 3.12. Check that Python and your shell are native ARM64 on Apple silicon with `python3 -c 'import platform; print(platform.machine())'`.
2. Compare the returned account and ARN privately with your intended sandbox. If the identity is wrong, select the intended named profile with `export AWS_PROFILE=your_profile_name` and repeat the AWS checks. Stop if the identity or Region is unexpected. Keep the full output private.
3. In AWS Billing and Cost Management, check Credits for remaining balance, eligible services and expiration. Under Budgets, verify the amount, scope and notification recipients. Confirm a maximum lab spend and cleanup time before deploying. A budget notification does not stop spending.
4. Confirm your chosen API project has quota and a tool-capable model. Keep credentials out of Git and chat.

## Reproduce Phase 1

With Python 3.12 and Node 24 on PATH, use an isolated environment from the repository root.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install uv==0.14.0
.venv/bin/uv sync --locked --inexact
make doctor
make check-1
env -u OPENAI_API_KEY make smoke-astra
```

Expect execution disabled, a passing suite and two templates under cdk.out. The final command should fail with an OPENAI_API_KEY error. This is a deliberate negative test. No model request should occur. Inspect the templates for an HTTPS denial on S3 and no IAM grants.

## Live provider check · 2026-12-18

Choose one of openai, gemini or compatible. Supply a model ID available to your API project. The command below prompts in zsh, keeps the key out of shell history and discards it on exit. It can incur provider charges. No AWS credentials are needed for this test.

```zsh
(
  unset LLM_BASE_URL LLM_RESPONSE_MODEL OPENAI_BASE_URL OPENAI_CUSTOM_HEADERS
  unset OPENAI_ORG_ID OPENAI_PROJECT_ID OPENAI_ADMIN_KEY
  read -r 'LLM_PROVIDER?Provider (openai/gemini/compatible): '
  read -r 'LLM_MODEL?Model ID: '
  read -r 'response_id?Exact response model if different (Enter for same): '
  export LLM_PROVIDER LLM_MODEL
  export LLM_RESPONSE_MODEL="${response_id:-$LLM_MODEL}"
  case "$LLM_PROVIDER" in
    openai) variable=OPENAI_API_KEY ;;
    gemini) variable=GEMINI_API_KEY ;;
    compatible)
      read -r 'LLM_BASE_URL?Trusted HTTPS API root including version: '
      export LLM_BASE_URL
      variable=LLM_API_KEY ;;
    *) exit 1 ;;
  esac
  read -rs 'secret?Provider API key: '
  echo
  export "$variable=$secret"
  make doctor && make smoke-llm
)
```

Only use a custom endpoint you trust with that provider's key. A compatible API root excludes the chat/completions suffix. For model aliases check provider documentation for the version. The existing make smoke-astra command remains an OpenAI shortcut.

Expect one JSON line with live mode, disabled execution, UTC time, selected provider, requested and returned model IDs, sample and matching observation and reply. Retain only that line. Missing credentials must fail before network access. For authentication failures check the selected project and key. For protocol failures check tool support and exact returned model version. Avoid repeated paid retries. No live provider has been verified yet.

Complete the [AWS preflight](docs/aws-setup.md) separately before any deployment.

## Phase 2 · Offline acceptance

Run from the repository root with the Phase 1 environment. No AWS, model credentials or real parcels are involved.

```sh
make check-2
make replay CASE=parcel-backlog
make replay CASE=parcel-frozen
```

1. Confirm the first report says replay and scripted. Find obs-1 at 120 parcels, allow_increment citing obs-1 and one change. Confirm obs-2 is 60 and obs-3 and obs-4 are zero. RESOLVED must occur at 180 virtual seconds.
2. In the frozen report look for zero passes, one change and ESCALATED at 900 seconds. The CLI returns success because this is the expected incident outcome.
3. Run either case again. Values and event order should repeat. No manual reset is needed. The suite also exercises invalid evidence and policy denial.

## Phase 3 · Local sale checks

Use Java 21 and Maven 3.9 with the existing Python setup. Initial Maven dependency resolution requires network access. Docker is needed for image checks.

```sh
make check-3
docker build --platform linux/amd64 -t festiveops-shop:phase3 lab/shop
docker build --platform linux/amd64 -t festiveops-load:phase3 lab/load
docker image inspect festiveops-shop:phase3 festiveops-load:phase3 --format '{{.Architecture}} {{.Os}}'
```

Expect passing Python and Java suites, both replay outcomes, two amd64 Linux images and a local sale template under cdk.sale.out. The Java suite uses MockMvc and a fake order store. No live credentials are required.

## Phase 3 · Validate the safeguards locally

The pinned CDK CLI enables the bootstrap render test. A checkout without this local binary skips that test. Run the following with cfn-lint and cfn-guard available. Keep private generated files in ignored directories.

```sh
npm install --prefix .venv/cdk-cli --ignore-scripts --no-audit --no-fund --save-exact aws-cdk@2.1151.0
mkdir -p cdk.out/bootstrap
.venv/bin/python -m infra.bootstrap > cdk.out/bootstrap/CDKToolkit.json
cfn-lint -r ap-south-1 -t cdk.out/bootstrap/CDKToolkit.json infra/cleanup.yaml
cfn-guard validate --rules infra/bootstrap.guard --data cdk.out/bootstrap/CDKToolkit.json --output-format json
cfn-guard validate --rules infra/cleanup.guard --data infra/cleanup.yaml --output-format json
```

Expect four bootstrap rules and three cleanup rules to pass. These checks exercise project-specific constraints. No live AWS call is made. The offline sale template contains an ExpiryUTC parameter. Use the operator to generate the live account-bound template with resolved zones and the actual expiry.

## Phase 3 · Live verification procedure

**Live run started on 19 December 2026.** See the [run record](docs/branches/phase-3.md) before repeating any steps. Do not execute the following steps as part of documentation verification. The two setup stacks already exist in the original sandbox. Before resuming, confirm CloudWatch telemetry access and a way to export evidence. The operator policy alone does not grant those reads.

Complete the [cost and access checklist](docs/aws-setup.md) before this section. Use the intended sandbox profile, CDK v2 CLI, a bootstrapped account/Region, a cleanup reminder and a single operator. Confirm the stack name in environments/sale-lab/lab.toml. Set LAB_ACCOUNT to the independently verified sandbox account, LAB_REGION to the approved Region, LAB_OWNER to your owner tag, LAB_CONFIRM to the stack name and LAB_EXPIRES to an ISO 8601 timestamp with UTC offset within four hours. Only after reviewing costs set LAB_BUDGET_REVIEWED=yes. Export these in the operator shell. Never supply model keys to the lab.

1. Run `make synth-sale`. Inspect the template and IAM changes. Run `make lab-up` only for an approved disposable deployment. Review the CDK prompt. Verify that SaleExpiry was created first and that its start matches the Expires tag in UTC. Export logs and evidence before that time. The lab stack automatically requests its own deletion at expiry. Verify three stable services and one healthy ALB target.
2. Run `make baseline`. The driver waits for its task to stop. Inspect at least three whole UTC minutes. Require at least 100 attempts per minute, completed plus failed equal attempted, probe success one, heartbeat one, ALB p95 at most 0.8 seconds and failed fraction at most 0.01. The baseline driver rejects any failure, fewer than three full minutes, skipped minutes, missing or failed probes and minutes with fewer than 100 completed purchases. It cannot verify ALB latency or metric delivery. Inspect checkout log streams per task. Driver completion alone cannot verify these objectives.
3. Run one of `make inject CASE=surge`, `make inject CASE=payment-down` or `make inject CASE=slow-payment`. Save timestamps, target counts, CPU, latency, errors and completed orders. Surge should increase saturation. Zero payment capacity should produce checkout errors. Slow payment should raise latency without requiring high checkout CPU. These are hypotheses awaiting calibration.
4. After each case run `make demo-reset` then `make baseline`. Repeat each case twice. Inspect the recorded measurements and alarms. Reject missing samples. If a fault command fails, inspect the actual ECS state before retrying and reset once the driver stops. Never modify shared infrastructure.
5. Export evidence before deletion. Set LAB_DELETE to the full approved CloudFormation stack ID from the console, then run `make lab-down`. Verify the lab services, ALB, ENIs, orders table and log group are gone. Review residual ECR and bootstrap storage. Do not delete shared resources.

## Phase 3 preflight follow-up · 2026-12-18

Run `make aws-preflight` after account access changes. Check each result against the [AWS guide](docs/aws-setup.md). This command makes read-only AWS calls. Keep billing details private.

## 20 December · From the Phase 3 measurements to an incident timeline

From a configured checkout, run the following offline. The local database under build/ is ignored. Running the replay twice leaves one copy of each transition. The original identifiers were redacted, so the importer assigns offline identities by date, alarm and timestamp.

```sh
make check-4
make sale-report
make incident-replay
make timeline
make sale-preview
.venv/bin/python demo/build.py
```

Open [the viewer](demo/index.html) directly. Compare 03:52 and 04:04 in the two 200-user trials. Run the preview again with an out-of-bounds target. Expect a hold and no effects.

```sh
.venv/bin/python -m festiveops.adapters.sale_policy docs/branches/faults-20261220.json 03:52 --desired 4
```

The optional investigator sends four numeric samples and generated evidence references to the selected provider. A configured model and corresponding environment credential are required and usage may incur charges. The final argument selects the last complete minute. No network call is part of the default tests.

```sh
.venv/bin/python -m festiveops.adapters.sale_investigate docs/branches/faults-20261220.json 03:55
```

**Offline scope.** Phase 4 tests synthesize a separate AWS intake stack and exercise the DynamoDB client with a test double. They cover 100 concurrent deliveries, restart after commit and before acknowledgement, stale events and missing telemetry. No live queue, DynamoDB worker, operator API or autonomous actuator was deployed. The calculator verifies three healthy full minutes from measurements. A queue transition to OK alone does not establish recovery.

## 20 December · Phase 3–8 evidence review

A fresh local replay of the two recorded files produced 29 transitions, comprising eight ALARM, 14 OK and seven INSUFFICIENT_DATA entries. The following check compares the full timeline before and after reimport. Those counts include startup and idle transitions outside the eight trial intervals.

```sh
mkdir -p build
review_dir=$(mktemp -d build/review.XXXXXX)
for pass in 1 2; do
  .venv/bin/python -m festiveops.intake --db "$review_dir/events.db" replay docs/branches/faults-20261219.json docs/branches/faults-20261220.json > "$review_dir/$pass.json"
done
cmp "$review_dir/1.json" "$review_dir/2.json"
```

See the [trial CSV](docs/branches/trial-results.csv) for per-run outcomes and the [review](docs/implementation-review.md) for work that still needs live acceptance.
