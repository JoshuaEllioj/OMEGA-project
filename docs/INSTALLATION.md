# Installation and development

## Public beta

The first public beta is not available yet. No installer or downloadable binary is published by this repository at the moment. A verified build will be attached to a GitHub Release when it is ready.

## Development prerequisites

- Windows 10 or 11 for the current desktop path.
- Python 3.11 or newer for the local core and tests.
- Node.js and npm for the desktop frontend.
- Rust and the Tauri build prerequisites for desktop packaging.
- A compatible local model provider for conversational use. OMEGA's capability layer is designed to remain provider-independent.

## Set up the source tree

From the repository root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
Set-Location apps\desktop
npm ci
npm run build
Set-Location ..\..
```

Run the Python verification suite:

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

## Run the local development app

The local core uses a per-process bearer token. Set the same value for the core and the Vite development client; do not hard-code it in source files.

In one PowerShell terminal:

```powershell
$env:OMEGA_AUTH_TOKEN = "choose-a-local-development-token"
.\.venv\Scripts\python.exe -m omega.server --token $env:OMEGA_AUTH_TOKEN
```

In a second terminal, from the repository root:

```powershell
$env:VITE_OMEGA_AUTH_TOKEN = "choose-a-local-development-token"
Set-Location apps\desktop
npm run dev
```

The packaged desktop application starts and manages its own local core. Packaging instructions will be finalized with the first verified beta build.
