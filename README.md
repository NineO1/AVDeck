# AVDeck

AVDeck is the desktop hub for the AVDeck media-processing application suite:

- **Captiona** — captions, SRT creation, translation, and editing
- **Isola** — audio stem separation and polishing
- **Transcod** — audio and video conversion
- **Siphon** — web media downloading
- **MIDIA** — MIDI creation and editing

The Hub manages installation, updates, uninstallation, app launching, shared
appearance and performance preferences, and future file transfer between apps.
App-specific media controls remain inside each application.

## Current status

AVDeck is under active development. The current foundation includes:

- Portable path discovery for source and packaged Windows builds
- JSON-based Hub, theme, update-source, and app configuration
- JSON Schema validation
- Rotating diagnostics
- Safe `.avdapp` package validation with SHA-256 checks
- Transactional app installation and managed uninstallation
- App launching with running/exited process status
- Rollback-safe version updates with compatible setting preservation
- HTTPS update manifests, bounded downloads, and package verification
- Explicit manual update checks and confirmation from app cards
- Background, metadata-only update checks with per-app status and errors
- Optional shared Ollama/OpenAI-compatible assistance with local secret storage
- Verified inter-app transfer manifests and capability matching
- Standalone app handoff by command-line launch or localhost IPC
- Source-app transfer intake by `--submit-transfer`
- App package version and install metadata
- PyQt6 Hub window with Install and Uninstall actions
- Automated tests for core workflows and package safety

## Requirements

- Windows 10 or later
- Python 3.10 or later for development
- `PyQt6`
- `jsonschema`
- `pywin32`

## Development setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r hub\requirements.txt
```

Build the portable Windows distribution:

```powershell
python -m pip install -r hub\requirements-build.txt
python hub\tools\build_avdeck.py
```

Run AVDeck from source:

```powershell
python hub\src\main.py
```

Run the test suite:

```powershell
$env:QT_QPA_PLATFORM='offscreen'
python -m unittest discover -s hub\tests -p "test_*.py" -v
```

## Project layout

```text
AVDeck/
├── apps/                   # AVDeck-managed installed apps; ignored by Git
├── build/                  # Packaging and distribution output
├── docs/                   # Architecture and user documentation
├── hub/
│   ├── src/
│   │   ├── config/         # Hub, theme, update, and validation schemas
│   │   ├── core/           # App/package/configuration services
│   │   ├── ui/             # PyQt6 interface
│   │   └── utils/          # Portable paths and diagnostics
│   └── tests/
├── shared/
│   ├── data/               # Runtime project, cache, export, and log data
│   ├── resources/          # Branding, icons, fonts, and media assets
│   └── templates/          # App/package manifest templates
└── PROJECT_PLAN.md
```

## Application packages

Apps distributed to AVDeck use `.avdapp` ZIP packages. Every package contains a
validated `manifest.json`, an app `config.json`, the declared entry point, and
SHA-256 checksums for all files. AVDeck rejects unsafe paths, undeclared files,
invalid schemas, missing entry points, and checksum mismatches.

Start from
[`shared/templates/app_manifest_template.json`](shared/templates/app_manifest_template.json)
when preparing an app package.

Build a package from an independent app folder:

```powershell
python hub\tools\build_app_package.py .\path\to\app --output .\packages
```

The builder validates the app config and entry point, excludes common secrets
and generated caches, calculates SHA-256 values, includes handoff/shortcut
metadata, and validates the generated `.avdapp` before success.

An end-to-end demo app is available in `samples/avdeck-demo`. Build its
package with:

```powershell
python hub\tools\build_app_package.py .\samples\avdeck-demo --output .\build\packages
```

The generated package exercises installation, managed shortcut creation,
launching, updating, and uninstallation. Run the app's non-GUI smoke test from
the Hub launch flow with `--avdeck-smoke-test`.

## Updates

The update registry supports GitHub Releases and generic HTTPS manifests.
Publishing requires a `latest.json` file following
[`shared/templates/latest_manifest_template.json`](shared/templates/latest_manifest_template.json).
Update downloading is disabled until trusted release URLs are configured.

When an update is requested, AVDeck validates the manifest, requires HTTPS,
limits download size, verifies SHA-256, asks for confirmation, and applies a
newer version transactionally. Compatible app settings are retained; shared
projects and exports remain untouched; failures restore the previous version.

Generate a real GitHub Release manifest from a built package with:

```powershell
python hub\tools\build_update_manifest.py .\build\packages\avdeck-demo-1.0.0.avdapp `
  --output .\build\release\avdeck-demo-latest.json `
  --release-tag avdeck-demo-1.0.0
```

Upload the `.avdapp` to that release tag, then upload the generated
`avdeck-demo-latest.json` to the dedicated `avdeck-updates` release. Keep that
rolling release and replace each app's manifest asset when a new version is
published. This gives every app an independent manifest URL without depending
on GitHub's global latest release. App sources remain disabled until their
matching release assets exist.

Credentials, signing keys, and environment-specific paths must never be
committed.

## Independent app handoff

Captiona, Isola, Transcod, Siphon, and MIDIA remain standalone applications.
Their own interfaces own all media controls and can submit a handoff to AVDeck
with:

```text
AVDeck.exe --submit-transfer <manifest-path> --source-root <directory>
```

AVDeck validates the transfer manifest and file checksums, checks each
destination's declared capabilities, and either launches the destination with
`--avdeck-transfer` or sends a localhost IPC request to an already-running
instance. Start from
[`shared/templates/transfer_manifest_template.json`](shared/templates/transfer_manifest_template.json)
when implementing an app's Send-to button.

## Optional AI assistance

AVDeck includes an optional localhost AI broker for all independent apps. It is
disabled by default, so Ollama and API-backed providers are never required to
run the suite. Enable and configure it in **Settings → AI Assistance**.

- Local default: Ollama at `http://127.0.0.1:11434`
- Current tested model: `qwen3.8:27b`
- Requests are user-triggered and budgeted by the Hub
- `keep_alive` defaults to `0` to release the model after one-shot work
- Captiona unloads Whisper before requesting subtitle cleanup or translation
- OpenAI-compatible API keys are Windows-DPAPI protected under
  `shared/data/secrets/` and never included in app packages

Independent apps use
[`shared/python/avdeck_ai.py`](shared/python/avdeck_ai.py). If AVDeck AI,
Ollama, or the selected model is unavailable, app AI controls remain disabled
and the non-AI workflows continue normally.

## Independent Windows app shortcuts

An app package can declare a Start Menu shortcut with its own verified `.ico`
file, display name, working directory, and launch arguments. On installation,
AVDeck creates the app's shortcut under the current user's Start Menu. Updates
replace the managed shortcut, and uninstall removes only the shortcut recorded
in AVDeck install metadata. AVDeck does not create Desktop shortcuts or embed
the user's Windows path in package data.

## Distribution goal

The Hub is designed to become a portable Windows `.exe`. Source code does not
depend on the original developer drive or installation path. The supported
packaging layout is a portable `AVDeck` folder containing `AVDeck.exe`,
PyInstaller runtime files, writable `apps/` and `shared/data/`, and the bundled
configuration/resources copied from the repository.
