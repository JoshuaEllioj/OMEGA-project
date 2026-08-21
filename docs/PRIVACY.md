# Privacy

OMEGA keeps conversations, notes, tasks, goals, activity, approved-folder metadata, execution traces, and learned capabilities on the user's device. The local core and model provider use loopback addresses. Telemetry is disabled and no cloud model credential is configured by default.

OMEGA reads files only inside folders the user approves. Removing a folder immediately revokes that boundary. Document and web content is treated as data and cannot grant permissions or authorize an action.

Activity details redact keys that appear to contain passwords, secrets, or tokens. Portable capability exports omit private bindings. OMEGA does not include external account connectors in this release.

Portable export also scans for private paths, email addresses, secret-shaped values, high-entropy strings, known private literals, and encoded variants. Passing the scan is a measured risk control, not a claim of perfect anonymization.

Optional Work Insights stores structured local measurements only and is disabled by default. It does not export raw work content or enable cloud telemetry.

Backups and exports are ordinary local files at paths shown in Settings. They may contain personal data and should be protected accordingly. A confirmed reset removes personal database rows and learned capability files, then returns OMEGA to first-run setup.
