<!-- Operator record | Phase 1 | Trace the actual preflight checks -->
# Phase 1 learning notes · 2026-12-18

The shell located the AWS CLI. Its profile supplied a Region. The CLI sent a signed identity request to AWS Security Token Service. This checks who the credentials represent without creating infrastructure.

| Evidence | Symptom or observation | Where to look |
|---|---|---|
| PF-01 | Python 3.12.7, ARM64 host | Shell path and Python version manager |
| PF-02 | STS endpoint unreachable on first attempt, approved retry succeeded | Network permissions before credential changes |
| PF-03 | No Astra executable or Astra-named environment variable detected | Operator access method and credential configuration |

These are preflight references only. There is no application method or live tool trace to follow yet. See [operator checks](TESTING.md).
