# Python dependency policy

ClawSlip targets Windows x64 with Python 3.12. Runtime dependencies are exact-pinned in `requirements.txt`, and `requirements.lock` records the resolved runtime tree with distribution hashes. The lock was generated with `uv pip compile` against the official PyPI index for `x86_64-pc-windows-msvc`.

For a development or build environment, install `requirements-dev.txt`. It points to a full development lock containing the runtime tree plus the exact PyInstaller, Ruff, and build-tool transitive dependencies.

```powershell
uv venv .venv
uv pip install --python .venv\Scripts\python.exe -r requirements-dev.txt
```

## Selected versions

| Package | Version | Reason |
| --- | --- | --- |
| Pillow | 13.0.0 | First release identified by the audit as fixing the listed Critical and High Pillow advisories |
| cryptography | 51.0.1 | Current compatible release, above the previous `<50` ceiling and after the 50.0.0 security fixes |
| pywin32 | 312 | Current Windows release used by USB, tray, and native window integration |
| websockets | 16.1.1 | Latest 16.x release retained to avoid an unreviewed 17.x sync API change |
| PyInstaller | 6.22.3 | Reproducible portable build tool, locked with its transitive dependencies |
| Ruff | 0.17.8 | Reproducible lint tool |

## Unresolved advisory

The audit reports CVE-2026-137940 as affecting Pillow 13.0.0 and gives no known fixed release. ClawSlip does not open user-supplied or remote image files. Pillow is used to render the bundled ClawSlip header, compose local text, and write PNG previews. This reduces the reachable input surface but does not replace an upstream fix. Do not add arbitrary image ingestion without a new review. Re-run the dependency audit when Pillow publishes a fix and update both pins and the lock file together.

The selected cryptography 51.0.1 release removes the old `<50` constraint and includes the audit's fixes through 50.0.0. The OpenClaw Ed25519 and WebSocket regression tests pass with the selected versions.
