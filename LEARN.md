<!-- Operator record | Phase 1 | Trace the actual preflight checks -->
> **2026-12-20 | Local Phase 4 through Phase 8 update**
> A fast failed checkout can have low latency. Inspect Failed, Attempted, ProbeSuccess, the heartbeat and the two dependency probes before interpreting a recovery streak. See the [current verification runbook](docs/local-acceptance.md). Earlier deployment records describe their original revisions.

# FestiveOps learning notes

## Phase 1 · 2026-12-18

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

## Phase 2 · 2026-12-18 · First incident trace

1. bootstrap.replay calls build, which creates a new Parcel, Clock and MemoryStore. Replay.decide asks for the registered read. Parcel.read returns obs-1 with 120 parcels and one worker.
2. Runner.advance asks again. The proposal cites obs-1. policy.evaluate allows one increment. Parcel.apply sets the worker count to two and increments its generation.
3. The runner owns the clock. obs-2 at 60 seconds measures 60 parcels. obs-3 at 120 and obs-4 at 180 both measure zero. verification.streak now counts two passes. Version 5 is RESOLVED.
4. With the frozen adapter the sixteenth observation still measures 120 at second 900. The final event records deadline and ESCALATED.

For a denied proposal inspect the event rule and its cited IDs in policy.py. For a false pass inspect timestamps and units in verification.py. For a stale checkpoint inspect MemoryStore.commit in runner.py. For an unexpected trajectory inspect the net rate in Parcel.read.

## Phase 3 · 2026-12-18 · Local test trace

CheckoutTest.duplicateOrder posts the same demo key twice. Checkout.checkout looks up orderId using a consistent read. The first call invokes synthetic authorization and stores a row with attribute_not_exists. The second call finds the row. Both HTTP responses are 200 and the test observes one authorization. This test uses a stub.

For 503 inspect Checkout.unavailable and the dependency field. For a missing customer count inspect Window.record and Window.data in lab/load/metrics.py. For an apparently successful deployment that still uses normal payment inspect verify_services in infra/operator.py. For missing ALB registrations inspect the listener targets, task port and security group paths in infra/sale.py.

Phase 3 review · 2026-12-18. inspect_account in infra/preflight.py separates successful identity verification from service access. probe removes raw AWS messages from the report. A denied billing check cannot hide the CloudFormation result.

## Phase 3 · 2026-12-19 · Reading deployment failures

The zone fix is a worked example of why a successful synthesis can still produce an unusable deployment. The first live-target assembly contained dummy1a and dummy1b. The CLI received an existing directory and could not ask the application to synthesize again. Now [lookup_zones](infra/operator.py) assumes the lookup role and filters for available standard zones. [synthesize](infra/sale.py) supplies that list to the CDK app. The observed subnets were ap-south-1a and ap-south-1b, with an empty missing-context list.

| Symptom | First place to look |
|---|---|
| Preflight succeeds, but a service is denied | Read each result from inspect_account. Command success means the report ran. |
| New runs stop at a budget check | Inspect _spend and check_spending in [spending.py](infra/spending.py). Check subscription presence, period and costs in USD. |
| Cleanup fails before DeleteStack | operate calls ecs.list_tasks first. Confirm cluster name, operator policy and driver state. |
| An expiry timer is absent | Check for the sale stack. The persistent cleanup group is empty between runs. During a run inspect SaleExpiry and its dependencies. |
| The driver exits successfully but recovery is unclear | Window.healthy requires a completion, zero failures and a successful probe. Check three complete minutes, request volume and ALB p95 separately. |
| A policy looks right but an action fails | Compare live names with [policy patterns](docs/sale-operator-policy.json). Simulation used representative ARNs. Capture the first denial before granting more access. |

## Phase 3 · Why two flash sales matter

In the [200-user trial](docs/branches/phase-3.md), CPU and latency improved while demand was still high. The second run never crossed those limits. A historical policy preview at 03:52 UTC can justify considering a second task. Reusing that observation to scale several minutes later would ignore fresher measurements. Always recheck the service before acting.

## 20 December · Phase 3 trace into the Phase 6 policy preview

Use `make sale-preview`. At 03:52 UTC, the [second export](docs/branches/faults-20261220.json) shows 10,763 attempts and 17 errors. The error count alarm can fire even though the failure rate is only 0.16%. Average checkout CPU was 95.29%, and p95 was 1,397.58 ms.

1. [assessment](src/festiveops/adapters/sale_report.py) validates the counters and identifies saturation from CPU. It receives measurements without the operator's trial name.
2. [preview](src/festiveops/adapters/sale_policy.py) uses the later service snapshot as a replay assumption, checks headroom and builds an observation with evidence ID `cpu.20261220.0352`.
3. [evaluate](src/festiveops/core/policy.py) allows a single increment from one to two for operator review. Requesting four returns `deny_capacity`. Neither branch starts a container.
4. The next two healthy minutes under load do not meet the three-minute streak. A later five-user run meets it. This is why the [Phase 7 evidence](docs/implementation-review.md) cannot prove a scaling benefit.
