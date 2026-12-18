<!-- Operator record | Phase 1 | Preflight checks before any deployment -->
# Phase 1 operator checks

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

1. Confirm the branch is `phase-1/bootstrap` and Python is 3.12. Check that Python and your shell are native ARM64 on Apple silicon with `python3 -c 'import platform; print(platform.machine())'`.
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
