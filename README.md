# OMEGA

> A persistent AI architecture designed to accumulate, revise and reuse experience over time.

OMEGA explores an AI system that can retain more than conversation history. It records successful work as bounded, inspectable experience; checks whether that experience is still valid; and reuses it when the same kind of work appears again.

## What OMEGA is trying to solve

Persistent memory can retrieve an old fact or message, but it does not by itself answer the questions that matter for reliable reuse:

- Is the remembered procedure still valid?
- What changed since it was learned?
- Can it be corrected without silently rewriting its history?
- Can it be reused without asking a model to improvise the same work again?

OMEGA treats those as separate architectural concerns:

- **Accumulated experience** stores traces, outcomes, assumptions, and corrections.
- **Validity and invalidation** track dependencies and mark stale experience for review when its premises change.
- **Corrections** create bounded, versioned changes instead of erasing the previous behavior.
- **Capability reuse** turns verified workflows into typed, permission-aware capabilities.
- **Model independence** keeps learned capabilities separate from the local model provider that helped create them.

## Architecture

```mermaid
flowchart LR
    UI[Desktop UI] --> Core[Local OMEGA core]
    Core --> State[(Durable state and capabilities)]
    Core --> Gate[Validity, permission and reality gates]
    Gate --> Tools[Approved local tools]
    Core --> Model[Interchangeable local model provider]
    State --> Gate
```

The current source tree contains the local runtime, a Windows desktop shell, schemas, tests, and product documentation. Normal operation is designed around local state and loopback services; model providers are replaceable.

## Current status

OMEGA is being prepared for its first public beta. The repository is useful as a technical landing page and source preview, but it is not yet a supported binary release.

The Capability Compiler is currently **experimental**: its reported results come from controlled replay/oracle experiments and should not be read as general real-world performance claims. Work Insights remains an opt-in shadow mode that proposes measured candidates without executing or activating them. Meta-Cortex is research-only and is not presented as a working product feature.

**First public beta: coming soon.**

A first public build is currently being prepared. Watch/star the repository if you want to know when it is released.

## Development

See [Installation](docs/INSTALLATION.md) for prerequisites and local development commands. The main verification suite is:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

Further context is available in the [User Guide](docs/USER_GUIDE.md), [Architecture](docs/ARCHITECTURE.md), [Privacy](docs/PRIVACY.md), [Security](docs/SECURITY.md), and [Known Issues](docs/KNOWN_ISSUES.md).

## Licensing

The licensing model is intentionally not finalized. See [LICENSING.md](LICENSING.md) before using the source beyond evaluation and discussion. Third-party components remain under their own licenses; see [Third-Party Notices](docs/THIRD_PARTY_NOTICES.md).
