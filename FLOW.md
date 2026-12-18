<!-- Operator record | Phase 1 | Observed preflight and pending gates -->
# Phase 1 flow · 2026-12-18

```mermaid
flowchart TD
    A[make check-1] --> B[Offline CDK synthesis]
    B --> C[Replay and template assertions]
    D[make smoke-astra] --> E{Configured?}
    E -->|No| F[Exit before network]
    E -. Yes, pending live proof .-> G[Strands requests one sample]
    G --> H[Validate complete turn]
    H --> I[Generate value and return tool result]
    I --> J[Require exact echo or fail]
```

The offline path and missing credential branch ran. Replay also exercised the exchange with synthetic streams. The smoke process has no persistent state. A restart creates a fresh challenge. No worker runs yet.

## Phase 1 revision · 2026-12-18

The diagram's smoke entry is now make smoke-llm. The operator selects a provider, model and corresponding credential. configure rejects conflicting settings. bind chooses Responses for OpenAI or Chat Completions for Gemini and compatible endpoints. Each validates both provider responses before reporting success. No automatic fallback occurs. The Astra shortcut remains available.

## Phase 2 · 2026-12-18 · Actual offline incident cycle

```mermaid
flowchart TD
    A[Validate TOML and select trusted factory] --> B[Create isolated clock, ports and store]
    B --> C[Request replay decision within budget]
    C --> D[Read and record scoped observation]
    D -->|Breach| C
    D -->|Healthy| H
    C --> E[Check proposal against evidence and policy]
    E -->|Denied| F[Escalate]
    E -->|Allowed| G[Set simulated capacity once]
    G --> H[Advance one window and sample]
    H -->|More samples needed| H
    H -->|Budget exhausted| F
    H -->|Required streak| I[Resolve]
```

Each advance commits one version and event. A failed sample resets the streak. Invalid observations or failed ports escalate. Terminal calls are inert. The CLI prints the timeline. Restarting runs a new simulation from the manifest.

## Phase 3 · 2026-12-18 · Proposed cloud path with locally tested components

The operator validates scope and account, then synthesizes an account-bound assembly for CDK deployment. Baseline and injection require matching owner, profile digest, service counts and target health. A one-off Locust task posts synthetic requests to the internal ALB. Checkout reads the order first, calls synthetic payment over Service Connect and inserts conditionally. A repeated key returns the same completion. Failed payment returns 503.

Complete UTC minutes go to CloudWatch, including separate probe timing. Reset restores normal capacity and verifies the actual revision. A failed launch can leave a fault active. Inspect before resetting. A process restart cannot resume a launch automatically. No cloud path or alarm has been observed yet.

Phase 3 review · 2026-12-18. The read-only preflight collects independent account checks before the existing operator path. The current run stopped before deployment due to subscription and authorization errors.
