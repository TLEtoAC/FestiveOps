<!-- Integrator | Phase 1 | Dispatch ledger -->
Base 91def74. User approved parallel Codex engineering in place of Astra engineering. Shared input is the master plan sections 3, 5, 9 and 10. No deployments, credential access, Git operations or writes outside owned paths by delegates. Deadline for silence 08:15 UTC. Backups are fresh Codex sessions with the same scope and verified progress.

| Task | Role | Ownership | Dependencies and acceptance |
|---|---|---|---|
| L1 | Lab | infra/, tests/test_infra.py | aws-cdk-lib, constructs. python -m infra.app synthesizes two minimal safe configurable stacks offline, pytest tests/test_infra.py |
| C1 | Core | src/festiveops/core/, tests/test_core.py | Pydantic v2. Minimal DecisionProvider fixture, replay only, pytest tests/test_core.py |
| A1 | Integrator | remaining files | provider smoke, locking, CI, docs, make check-1 after L1 and C1 |
| R1 | Red Team | read only | review integrated tree after L1 C1 A1, identify gate blockers and test gaps, inspect make check-1 |

## Phase 1 provider revision · 2026-12-18

Base 01995fa. Operator replaced Astra exclusivity with user-selected LLMs. Same constraints as above, silence deadline 08:25 UTC.

| Task | Role | Ownership | Dependencies and acceptance |
|---|---|---|---|
| A3 | Integrator | provider bindings, tests, commands, knowledge artifacts | OpenAI, Gemini and compatible endpoint selection, make check-1 |
| R3 | Red Team | read only | review credential routing and protocol enforcement after A3 binding changes, report concerns |

## Phase 2 · 2026-12-18

Base 8428675. Input §5 Phase 2 and frozen core/contracts.py. No cloud, provider, secrets or Git operations by delegates. Deadline 09:15 UTC, fresh Codex backups on failure.

| Task | Role | Ownership | Dependencies and acceptance |
|---|---|---|---|
| S2 | Simulator | src/festiveops/adapters/simulator/, environments/parcel-sim/, tests/test_simulator.py | Implement virtual clock, deterministic queue, TOML and replay decisions against frozen contracts. pytest tests/test_simulator.py |
| C2 | Core | remaining code and docs | bounded versioned transitions, registry, cumulative checks and two replays |
| R2 | Red team | read only | inspect integrated loop and test make check-2 |
