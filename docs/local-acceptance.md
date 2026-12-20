<!-- Phase 1 through Phase 8 | Engineering handoff | 2026-12-20 -->
# Local acceptance and the AWS boundary

Run `uv sync --locked` and `uv run --locked python -m infra.local_checks` from the checkout root with Python 3.12, Java 21, Maven, Node and the CDK CLI installed. This runs offline synthesis, pytest, the Java package, both parcel runs, recorded intake, simulated investigation and recovery, portability, evaluation and wheel packaging. It needs no model key or AWS credentials. Package managers may download dependencies.

Install the pinned CLI with `npm install --prefix .venv/cdk-cli --ignore-scripts --no-audit --no-fund --save-exact aws-cdk@2.1151.0` to include the bootstrap test. CI runs `make check-8`. The targets `make investigate CASE=slow-payment`, `make demo CASE=surge`, `make portability` and `make evaluate` are local. The lab lifecycle targets including `make demo-reset` and `make lab-down` remain live AWS operations. They are excluded from the offline gate.

## Container smoke test

Build the two lab images from the repository root.

```sh
docker build -t festiveops-local-shop lab/shop
docker build -t festiveops-local-load lab/load
```

Run the synthesis command below using the offline fixture or your reviewed inputs. Build the generated Docker context from the directory containing the Dockerfile in the new assembly. Replace ASSET_DIRECTORY with that directory.

```sh
python -m infra.control docs/control-fixture.json
docker build --provenance=false -t festiveops-local-control ASSET_DIRECTORY
python -m infra.container_smoke
```

The placeholder account and resource names are for synthesis only. Never deploy the fixture. The smoke test uses an internal Docker network, two real payment JVMs, a checkout JVM, the load image and a minimal DynamoDB HTTP stub. It forces a short payment timeout, changes the synthetic route and checks the next order. The separate Moto test covers approval, receipt loss and restart. Neither test spends AWS credits.

## What the evidence means

| Phase | Local evidence | Still requires AWS or a provider |
| --- | --- | --- |
| 1 | Lock, package, SDK identity rejection and simulated Strands decisions | Repeat the selected provider smoke and JSON decision in the deployed network |
| 2 | Parcel backlog and frozen queue through the bounded runner | None for simulation |
| 3 | Shop tests, two local payment endpoints, driver-to-observer contract and CDK | Recalibrate surge twice and check load distribution after adding the route read |
| 4 | Concurrent duplicate delivery, DynamoDB transactions, due lease, signed API structure, timeline and restart | Real EventBridge delivery, permissions, DLQs and worker termination |
| 5 | Scripted observations, no actuator in observe templates, provider outage | Real diagnosis quality, model latency and telemetry publication delay |
| 6 | Version, digest, independent approval proof, serialized conditional actions and receipt checks | Real IAM separation, stale authority and ECS timeout injection |
| 7 | Recovery streaks, drift, compensation, no-op recovery, replanning and core digest | Keep traffic running for three complete windows after readiness |
| 8 | Reproducible commands, traces, baselines, offline CI and documentation | Measured live trials, cost, cleanup evidence and final sign-off |

The local evaluation writes `build/local-trials.json`. It shuffles three repeats per case and controller with seed 17. Monitoring leaves faults in place. The rules controller waits for sustained CPU or restores a stopped primary. The scripted controller can propose a route change with simulated approval. Outcomes after simulated actions are fixtures. Wall times measure local code only. Virtual times, repeated deterministic outcomes and zero model calls cannot establish live effectiveness. Codex assisted with implementation and testing.

## Runtime and controls

The sale stack publishes a dedicated routing table, target group, ALB dimension, service names and alarm names. Checkout reads the route consistently before new payments. A missing item selects primary. The driver probes both fixed destinations separately. The observer looks up the exact LabId metrics. Recovery requires three consecutive complete UTC minutes with at least 100 customer attempts, no more than 1% failures, p95 at most 800 ms, a successful checkout probe and ready targets. Delayed or incomplete data cannot resolve the incident.

The scheduled Lambda is the operational entry point. Its one-minute ticks ingest before acknowledging SQS, lease due work and conditionally checkpoint progress with a timeline event. It persists an intent before invoking the isolated actuator. A resumed intent requests reconciliation only. An unknown outcome escalates. The retained synchronous worker is for adapter tests. The scheduled path uses the common verification routine and its own persistent sale transitions.

For local synthesis, pass a JSON file outside version control to `python -m infra.control PATH`. Use keys `account` (12 digits as a string), `outputs` (the sale stack output key/value map), `expires` (Unix seconds at or before lab expiry), `mode` (start with `observe`), and `secret` (the full Mumbai Secrets Manager ARN under FestiveOps/). The secret itself contains the selected LLM environment variables as JSON. Keep its contents out of the synthesis input. The resulting assembly is in `build/control`. The control stack is separate from the sale-only bootstrap. Its deployment requires a separately reviewed execution role. Never expand the sale operator to administrator access.

Use `dry_run` for policy previews. Only `execute` with `authorize` equal to `FestiveOps-Sale` creates the actuator. Payment capacity restoration also requires an explicit `maintenance` value of false. This is a lab setting. Disable execution before manual maintenance. Long tests can opt into 1,200 seconds of load with `LAB_EXTENDED_TRIAL=yes` after cost review.

The signed client uses `python -m festiveops.operator_cli ENDPOINT INCIDENT show`. Review the proposal, digest, evidence, expiry and conditional restoration terms. Use `events` with optional `--cursor`, `stop`, or `approve` or `reject` with `--digest DIGEST --version VERSION`. Grant only the intended execute-api routes to each operator. A stop cannot undo a request already sent to ECS.

Before resetting a lab, disable execution and drain outstanding invocations. The reset operator needs GetItem and UpdateItem on the exact sale routing table limited to the ROUTE#payment key. Check the normal payment revision and fresh baseline before the next trial. Export redacted evidence and remove the matching FestiveOps-Intake stack separately before deleting the sale stack. The sale timer does not remove the intake stack. Expiry inhibits work but does not remove scheduled invocations, retained build assets or secrets.

## Mumbai trial update, 20 December 2026

The [live trial](branches/aws-remediation-20261220.md) used the scoped deployment path in [intake_deploy.py](../infra/intake_deploy.py). The lab operator and owner are set to Sagar in this sandbox. Review those identity checks and the linked secret before adapting the deployment to another account. The command below generates an administrator review template locally from AWS metadata. It does not create the access stack.

```sh
.venv/bin/python -m infra.intake_deploy setup --account "$LAB_ACCOUNT"
```

An administrator provisions FestiveOps-IntakeAccess once using the generated template. It owns the empty API, deployment role, CloudFormation role and three runtime roles. Review the Lambda read policy for the CDK image repository as part of the bootstrap update. Deployers can publish code using the worker's model secret and the actuator's permissions. Keep this access limited to trusted operators.

With the owned sale stack active, use the same command with check, observe or dry_run in place of setup. Execution additionally takes execute and --confirm FestiveOps-Sale. It leaves payment restoration disabled by default. The scoped workflow uses a DynamoDB action claim, global lease and per-target cooldown even when reserved Lambda concurrency is unavailable. LAB_SURGE_USERS can reduce a surge below the configured maximum. Always collect evidence first, then use delete with --confirm and the full intake stack ID before deleting the sale lab. The separate access stack and CDK repository persist.

For a credential-free exercise, open [the browser simulator](../demo/simulator.html). Run its regression tests with `node --test tests/simulator.test.mjs`.
