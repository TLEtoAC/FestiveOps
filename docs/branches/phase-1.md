<!-- Operator record | Phase 1 | Branch scope, AWS usage and acceptance evidence -->
# phase-1/bootstrap · BLOCKED

Base commit `4cda02e` on main. This branch records the initial preflight on 2026-12-18. No application or infrastructure code has been delivered.

| File | Change and purpose |
|---|---|
| [CHANGELOG](../../CHANGELOG.md) | Records checks, ownership and open work |
| [DECISIONS](../../DECISIONS.md) | Preserves the provider requirement |
| [FLOW](../../FLOW.md) | Separates observed preflight from pending tests |
| [DOCUMENTATION](../../DOCUMENTATION.md) | Lists local versions and setup limitations |
| [LEARN](../../LEARN.md) | Explains the identity request and failure symptoms |
| [TESTING](../../TESTING.md) | Gives reproducible commands, expected observations and manual checks |
| This report | Records branch scope and gate evidence |

## AWS usage

| Service | Why it matters here | Observed result |
|---|---|---|
| AWS STS | Identify the account and principal before deployment | Identity returned in ap-south-1 |
| AWS IAM | Controls which account checks are allowed | Principal lacks budgets:ViewBudget |
| AWS Budgets | Verify spending alerts before starting a paid lab | DescribeBudgets denied. Credits and budget remain unverified |

No CDK or CloudFormation stacks were synthesized or deployed. No permissions changed. Python 3.12.7 and the host both reported ARM64. No Astra access method was established.

## Next gate

Resolve engineering authorization and obtain the Astra API contract. Complete the package, locks, CI, checks, fixture, synthesis and IAM review in Phase 1. Follow [the test guide](../../TESTING.md) for the live evidence. Neither make check-1 nor make smoke-astra exists yet. No independent Red Team review, council dispatch, failover or Architect verdict occurred. Merge and Phase 2 remain pending.
