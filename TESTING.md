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
4. Confirm whether your Astra subscription supports programmatic model calls and tool results. Supply the transport or SDK documentation, exact model ID, endpoint if applicable, authentication scheme and name of a configured credential variable or profile. Keep keys, tokens and signed URLs out of Git and chat. An interactive coding subscription alone does not prove API access.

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

## Live Astra check · separately billed

Review the [OpenAI API quickstart](https://developers.openai.com/api/docs/quickstart) and verify project credits and [model access](https://developers.openai.com/api/docs/models/gpt-6.3-astra). Run in zsh. The hidden prompt keeps the key out of history. The subshell discards it on exit. Do not paste it into chat.

```zsh
(
  export ASTRA_MODEL=gpt-6.3-astra
  read -rs 'OPENAI_API_KEY?Project API key: '
  echo
  export OPENAI_API_KEY
  make smoke-astra
)
```

Expect a JSON line showing live mode, execution false, UTC time, Astra model, sample and equal fresh observation and reply. Save only that line for review. A nonzero exit, missing result or mismatched values blocks the gate. Check project permissions for authentication errors and quota for rate limits. Avoid repeated paid retries. Report the redacted result and confirmation of the AWS budget review. Do not deploy either template.
