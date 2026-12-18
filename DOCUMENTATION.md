<!-- Operator record | Phase 1 | Environment inventory and evidence index -->
# FestiveOps · Phase 1 · 2026-12-18

[Branch report](docs/branches/phase-1.md) · [Operator tests](TESTING.md) · [Flow](FLOW.md) · [Debugging](LEARN.md) · [Decisions](DECISIONS.md) · [History](CHANGELOG.md)

The repository includes the Phase 1 package and CDK foundations. Python 3.12.7 runs natively on ARM64 and matches the planned interpreter. GNU Make 3.81 is available for future targets. AWS CLI 2.35.4 was used to inspect the default profile and verify identity in ap-south-1. See below for current configuration.

## Phase 1 implementation · 2026-12-18

Follow [setup and test instructions](TESTING.md). uv 0.14.0 generates uv.lock from pyproject.toml. The lock is generated metadata. Node 24.19.0 runs CDK's jsii process. Make disables the shared jsii cache for restricted workspaces. CI runs the offline gate on Python 3.12 and Node 24.

| Module | Role |
|---|---|
| festiveops.doctor | Reports architecture, versions and credential presence without values |
| festiveops.core.contracts and ports | Pydantic 2.14.4 rejects unknown fields. DecisionProvider returns one read using an absolute monotonic deadline in seconds |
| festiveops.adapters.astra.smoke | Strands 1.70.0 with OpenAI 3.73.0. Direct Responses API, explicit ASTRA_MODEL and OPENAI_API_KEY, 15 seconds per turn, no automatic OpenAI client retries |
| infra.app | CDK 2.279.0 builds CloudFormation templates offline. boto3 1.45.3 is available for later AWS adapters |
| tests | Core replay, simulated provider streams, template assertions, header, docstring and link checks |

Environment settings are read from the process. The example file is never sourced automatically. Only gpt-6.3-astra is approved. Endpoint overrides are rejected. There is no write mode or public incident API. Keep credentials outside Git. A new provider must implement the port, validate tool scope and deadlines and pass replay tests before registration.

Run `make synth` to regenerate cdk.out. FESTIVEOPS_STACK_PREFIX defaults to FestiveOps and accepts up to 119 letters, digits or hyphens beginning with a letter. FESTIVEOPS_REPORT_DAYS defaults to 7 days within 1–365. Generated templates and .venv are disposable local output. No cloud cleanup is needed. Templates retain storage on deletion, so future deployments need explicit storage cleanup.
