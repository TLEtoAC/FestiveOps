<!-- Integrator | Phase 2 | Offline incident loop acceptance -->
# Phase 2 · phase-2/incident-loop · 2026-12-18

Base 8428675. The operator deferred live LLM testing. No network or provider is needed for these incidents.

| Files | Change and reason |
|---|---|
| core/contracts.py, ports.py | Typed, scoped decisions, observations, objectives and port boundaries |
| core/runner.py | Single-owner versioned store, audit and bounded transition logic |
| core/policy.py, verification.py | Reject unsupported effects and count adjacent qualifying samples independently |
| adapters/simulator, environments/parcel-sim/manifest.toml | Deterministic queue, virtual clock, replay provider, configured limits and rates |
| bootstrap.py, Makefile, CI | Trusted factory registry, two CLI cases and cumulative checks |
| tests/test_runner.py, test_simulator.py, test_standards.py | Replay, denial, restart budget, stale versions, manifest and import checks |
| Root knowledge files, TESTING.md and docs/tasks.md | History, ADR 004, flow, setup, observed trace, manual tests and dispatch record |

## AWS usage

No new stacks, charges or permissions. The cumulative check synthesizes the Phase 1 S3 report and ECR image templates locally to catch regressions. The replay subprocess checks that AWS and model SDKs were never imported. State is in memory and disappears at process exit. The reported roughly $108 AWS credit balance is separate from authorization to spend.

## Evidence

See [setup and commands](../../TESTING.md). The initial make check-2 run passed 68 tests in 3.87 seconds plus both CLI cases. The backlog resolved with four measurements and one change at virtual second 180. The frozen queue escalated after 16 reads and one change at second 900. No live integration is claimed.

R2 independently repeated both cases and exposed false recovery from negative counts. Validation now rejects those observations even if an adapter bypasses model construction. The final suite passed 69 tests in 3.79 seconds. No failovers. Codex integrator acting as Architect reviewed the evidence and records **PASS** for the offline Phase 2 gate. Live model and cloud checks remain separate.
