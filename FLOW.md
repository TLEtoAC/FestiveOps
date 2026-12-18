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
