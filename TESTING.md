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

## Acceptance evidence still needed

The planned Make targets are unavailable in this preflight revision. Once implemented, run `make doctor`, `make check-1` and `make smoke-astra`. Check that execution is disabled, an absent credential fails without fallback and a live reply uses a fresh value returned by one harmless tool. Retain only redacted provider identity, tool name, observed test value, reply and UTC time. A replay cannot establish this result.

Record the CDK synthesis result and review permissions before any deployment. No load test or teardown is needed for the current revision.
