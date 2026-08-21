# Contributing

The first public beta is still being prepared. Until the licensing model and contribution workflow are finalized, please use GitHub Issues for reproducible bug reports and focused technical discussion.

Before opening an issue:

1. Check [Known Issues](docs/KNOWN_ISSUES.md) and the existing issues.
2. Reproduce the problem on a clean checkout when possible.
3. Remove personal data, local paths, credentials, tokens, and private files from logs or screenshots.
4. Include the OMEGA version, Windows version, provider configuration at a high level, exact steps, and the observed result.

For local checks:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
Set-Location apps\desktop
npm ci
npm run build
```

Do not commit build outputs, model files, local databases, generated logs, evaluation results, or secrets.
