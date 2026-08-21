# Architecture

OMEGA has three local processes:

1. The Tauri desktop owns the native window, tray lifecycle, and authenticated API proxy.
2. A standalone local core binds only to `127.0.0.1` with a random per-launch bearer token.
3. The local model service provides CUDA inference through its loopback API.

The core stores durable state in SQLite with write-ahead logging and full synchronization. Learned capabilities are versioned typed capsules stored separately from personal bindings. The execution VM validates input types, checks permissions at every tool boundary, records an audit journal, and rolls back reversible work after a failure.

Repeated successful traces are grouped into a workflow family. Compilation requires independent successful examples, produces a bounded natural-language trigger, and validates the capsule against current tool contracts. The first two matching reuses run in shadow verification. Ready reuse follows a deterministic path through a bounded top-32 candidate set and performs zero model calls.

Typed composition validates mapped input and output schemas, unions permission scopes, records exact dependencies, and forwards declared outputs. Dependency changes can mark downstream capabilities stale.

The model provider boundary supports the bundled Ollama path and a user-configured local OpenAI-compatible service. Persistent capabilities are provider-independent.

World Integrity stores current assertions and superseded history separately. Capabilities and goals declare explicit assumptions. When a premise changes, dependent items are marked **Needs review** before reuse. The Reality Gate returns only `ACT`, `VERIFY`, or `ABSTAIN`; it never executes work. Expected effects become persistent prediction obligations and are reconciled against observed outcomes.

The Capability Planner reads verified manifests only and uses a bounded search to maximize safe reuse while exposing minimal residual operations. Portable skills use the existing capsule and VM. Export removes private bindings, scans for private material, and signs the canonical capsule with an Ed25519 key protected by Windows DPAPI. Import remains inactive until signature, privacy, permissions, transitive dependencies, local bindings, dry-run, and target canary checks produce a local certificate.

Work Insights is an optional structured local projection. It never stores raw content, calls the model in the background, executes an action, or activates a capability. Its outputs remain non-authoritative candidates.
