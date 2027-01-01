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

CVE-2026-137940 (`ImageMath` `DIV_I`/`MOD_I` integer overflow on mode `"I"` TIFF inputs) affects Pillow 13.0.0. Re-checked PyPI on 2027-01-01: `13.0.0` remains the latest published Pillow release on PyPI, with no newer wheel available yet. ClawSlip does not use `ImageMath` and does not open user-supplied or remote image files; Pillow only renders the bundled ClawSlip header, composes local text, and writes PNG previews. Re-run the dependency audit once Pillow publishes a patched wheel on PyPI and update both pins and the lock file together.

## Bundled font asset

ClawSlip bundles `assets/fonts/wqy-microhei.ttc` (WenQuanYi Micro Hei, dual-licensed under Apache-2.0 / GPLv3; redistributed under Apache-2.0 with `licenses/wqy-microhei-Apache2.txt` included in the portable archive) as a fallback CJK font when Windows system fonts (`msyh.ttc` / `simhei.ttf`) are absent.

The selected cryptography 51.0.1 release removes the old `<50` constraint and includes the audit's fixes through 50.0.0. The OpenClaw Ed25519 and WebSocket regression tests pass with the selected versions.
