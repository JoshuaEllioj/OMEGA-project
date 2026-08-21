# Security

## Local boundary

The core refuses non-loopback binds. Each launch uses a random bearer token known only to the native desktop process. Requests are size-limited, JSON-validated, non-cacheable, and protected with content-type hardening.

## Permissions

Every tool declares input schema, side-effect class, permissions, reversibility, and error behavior. The runtime checks current grants immediately before execution. High-impact browser clicks and deletion always require explicit confirmation unless the user has deliberately granted standing authorization.

Filesystem paths are resolved before use and must equal or descend from an approved root. File deletion uses a recoverable application recycle area. Reversible tool journals are unwound in reverse order after workflow failure.

## Model and content safety

The local model cannot bypass tool contracts. The runtime rejects unsupported tool names and refuses to present an action as completed when no corresponding tool result exists. Document and browser text never changes permission state. Corrections can change arguments on one existing node only; they cannot add tools or permission scopes.

The first-run engine installer downloads from a fixed HTTPS endpoint, verifies the Windows publisher signature, and runs only after a user action.

## Reality and portable capability assurance

Changed world assumptions invalidate dependent capabilities and goals without rewriting their history. Unknown required reality causes verification or abstention; mismatched reality fails closed. High-impact tools still pass through the independent permission and confirmation boundary.

Portable skills are signed with Ed25519. The local private key is protected with Windows DPAPI. Import checks the signature, privacy scan, inferred permission graph, transitive dependency lock, target bindings, deterministic dry-run, and target canary. Only a resulting local certificate can mark the imported version Ready. Ambiguous bindings, revoked dependencies, permission gain, failed canaries, and stale assumptions stop activation.

## Reporting

Do not include personal data in a security report. Provide the product version, Windows version, a concise reproduction, and the relevant redacted activity entry.
