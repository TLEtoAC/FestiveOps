<!-- Operator record | Phase 1 | Trace the actual preflight checks -->
# Phase 1 learning notes · 2026-12-18

The shell located the AWS CLI. Its profile supplied a Region. The CLI sent a signed identity request to AWS Security Token Service. This checks who the credentials represent without creating infrastructure.

| Evidence | Symptom or observation | Where to look |
|---|---|---|
| PF-01 | Python 3.12.7, ARM64 host | Shell path and Python version manager |
| PF-02 | STS endpoint unreachable on first attempt, approved retry succeeded | Network permissions before credential changes |
| PF-03 | No Astra executable or Astra-named environment variable detected | Operator access method and credential configuration |

These are preflight references only. There is no application method or live tool trace to follow yet. See [operator checks](TESTING.md).

## Phase 1 smoke trace · 2026-12-18

PF-04 ran make smoke-astra. The module called configure in src/festiveops/adapters/astra/smoke.py. It found no OPENAI_API_KEY and exited before either model turn. No live observation exists.

PF-05 exercised test_exchange in tests/test_astra.py. Strands translated the replay call call_0, exchange validated the sample request and sent fixture-value back as its result. A wrong reply failed the check. For scope problems inspect ReplayProvider.decide in tests/test_core.py and its obs-1 fixture. For a missing template inspect infra.app.synthesize and the stack prefix.

## Phase 1 revision · 2026-12-18

PF-04 now maps to src/festiveops/adapters/llm/config.py. A missing provider stopped make smoke-llm locally. PF-06 replayed call_1 in tests/test_providers.py through the Strands Chat adapter. The first response carried an opaque signature. The second request returned it with the matching tool result. For a rejected endpoint inspect configure. For a model mismatch or incomplete reply inspect _Chat.create or _Responses._events in binding.py. No real model call was made.
