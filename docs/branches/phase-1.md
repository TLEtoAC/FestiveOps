<!-- Operator record | Phase 1 | Branch scope, AWS usage and acceptance evidence -->
# phase-1/bootstrap · BLOCKED

Base commit `4cda02e` on main. This branch records the initial preflight on 2026-12-18. Phase 1 implementation follows the initial preflight.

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

Two templates were synthesized offline. Neither was deployed. No permissions changed. Python 3.12.7 and the host both reported ARM64. No Astra access method was established.

## Implementation · 2026-12-18

- pyproject.toml, uv.lock, .env.example and .gitignore configure an installable Python 3.12 package, dependency versions and local file exclusions.
- Makefile, festiveops.doctor and .github/workflows/check.yml separate offline synthesis and tests from explicit live calls. Hosted CI status is unverified.
- src/festiveops/core defines typed read contracts and a provider protocol. tests/test_core.py owns the replay fixture. No scripted fallback is installed at runtime.
- src/festiveops/adapters/astra/smoke.py uses Strands Responses for a two-turn synthetic challenge. tests/test_astra.py supplies in-memory events. An exact returned model ID is required. A provider snapshot alias would fail closed pending review.
- infra/app.py and tests/test_infra.py create and inspect two configurable CDK CloudFormation templates. The control stack defines a private encrypted S3 report bucket with HTTPS enforcement and expiry. The workload stack defines immutable, scanned ECR storage for future images. Both retain data on deletion. Review found one deny policy and no IAM grants. Compute and networking are deferred.
- tests/test_standards.py checks authored headers, public docstrings, core imports, knowledge links and Make target names. The [task ledger](../tasks.md) lists Codex engineering assignments.

## Verification and verdict

Use [TESTING.md](../../TESTING.md) for setup and exact commands. make doctor reported native ARM64 and disabled execution. make check-1 ran offline synthesis and 22 initial tests. R1 independently reproduced duplicate ID collapse inside Strands and flagged missing provider metadata and model confirmation. The revised adapter checks raw calls before aggregation, preserves opaque metadata and verifies the response model on both turns. New replay cases cover duplicate IDs, truncation and identity mismatches.

make smoke-astra exited before network access because OPENAI_API_KEY was absent. The operator selected GPT-6.3 Astra and authorized Codex engineering. No live exchange, credit confirmation or budget approval is recorded. No session failovers. Architect verdict **BLOCKED** pending live proof and cost checks. No Phase 2 work or merge.

Final offline run passed 25 tests in 3.33 seconds. Independent R1 rerun passed 25 in 3.77 seconds and confirmed the three findings were resolved. Timing excludes standalone synthesis. The negative credential check again exited as expected.

## Provider revision · 2026-12-18 · BLOCKED

[ADR 003](../../DECISIONS.md) supersedes the Astra restriction above. The new src/festiveops/adapters/llm modules separate configuration, transport and challenge validation. Makefile, .env.example and doctor expose the selection. tests/test_astra.py retains Responses regression coverage. tests/test_providers.py exercises Gemini, compatible endpoints, version IDs, credential isolation and protocol errors. The five root records now cover that flow, its rationale, setup and debugging.

R3 verified signature forwarding offline and identified ambient header leakage. The integration now rejects conflicting SDK variables before opening the client and disables HTTP redirects. No failover occurred. make check-1 synthesized both unchanged stacks and passed 51 tests in 3.65 seconds excluding standalone synthesis. The zsh snippet passed syntax validation. Missing provider, OpenAI key and Gemini key all stopped before network access. No live keys were present.

Follow [TESTING.md](../../TESTING.md) for make smoke-llm and [AWS setup](../aws-setup.md) for the separate cloud gate. No AWS changes or deployments. Architect verdict remains **BLOCKED** pending the selected provider's live exchange and AWS cost confirmation.

## Operator update · 2026-12-18 08:42 UTC

The selected Gemini 3.5 Flash test timed out twice. The instrumented first turn reached 15 seconds before any tool result. The operator deferred further model testing and requested continued development. Integrate the offline foundation with these exceptions still open. No live provider approval or AWS spending authorization is implied.

## Live smoke verified · 2026-12-20 08:08 UTC

Ran `festiveops.adapters.llm.smoke` with `LLM_PROVIDER=gemini` and `LLM_MODEL=gemini-2.5-flash`. The two-turn Strands exchange returned `response_model=gemini-2.5-flash` and echoed the synthetic observation (`11effd000804adc3ae8f62b2`, `mode=live`, `execution=false`). Also wired `infra/cdk_cli.py` into `infra/bootstrap.py` and `tests/test_bootstrap.py` so `test_bootstrap_template` passes on Windows.
