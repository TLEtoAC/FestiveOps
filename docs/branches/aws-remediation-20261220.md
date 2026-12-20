<!-- Phase 3 lab and Phase 6–7 live verification | 20 December 2026 -->
# Checkout surge on AWS, 20 December 2026

**Result.** The scheduled worker and isolated actuator applied two scale-ups. Service health recovered under sustained load. Incident tracking did not pass the full acceptance test.

The Mumbai account reported 10 applied Lambda concurrent executions. The application used unreserved concurrency with a 30-second DynamoDB write lease, a 20-second actuator timeout, per-action claims and a 60-second target cooldown. The experiment used Qwen (qwen/qwen3.8-27b) via Groq. Payment capacity restoration and route changes were outside this trial.

## Evidence

The baseline had 1,200 successful attempts over four complete minutes. The first dry run escalated on a provider authentication failure. After the secret update, 130 users produced an allowed proposal to scale to two with no execution. The live experiment used 155 synthetic users for 20 minutes. The driver publishes whole UTC minutes only.

| UTC | Observation |
|---|---|
| 16:51:13 | Latency alarm opened. |
| 16:51:56 | The actuator applied 1 → 2 after Qwen cited 1,434 ms p95, 99.8% CPU and healthy dependencies. |
| 16:54–16:56 | ECS replaced the new task after a load balancer health check timed out. The worker withheld recovery credit. |
| 17:01:51 | Another incident applied 2 → 3 using the 16:59 sample at 804 ms and 80.57% CPU. The 17:00 sample subsequently showed p95 below 400 ms. The necessity of the third replica is unproven. |
| 17:04–17:06 | The final three complete traffic minutes had 27,900 successful attempts, zero failures, healthy probes and p95 of 38, 27 and 20 ms rounded up to whole milliseconds. |

CloudWatch reported 157,070 attempts and 3,321 failures over 19 full minutes (2.11% failures overall). Failed requests clustered around task startup and replacement. Two windows lacked dependency measurements. All three alarms returned to OK and three healthy targets were present before teardown.

## Outstanding acceptance issues

- The first action's incident expired. The second remained in VERIFY. Two newer incidents resolved with natural_recovery because their individual records had no changes. Two older incidents remained OPEN. An alarm's LATEST record owns its due pointer, so a new occurrence can displace an unfinished one.
- Consider linking related alarms to one service-level recovery and keeping a due record per unfinished occurrence. Test repeated ALARM → OK → ALARM deliveries while verification is active.
- Recheck the newest available telemetry before another scale-up. This run used a 65-second publication allowance. Check startup readiness and load distribution during cold starts before repeating.
- The data demonstrates functional scaling and eventual health in this trial. It does not establish a causal latency benefit, complete incident closure, or production readiness.
