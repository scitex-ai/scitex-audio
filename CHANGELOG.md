# Changelog

All notable changes to `scitex-audio` are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/);
versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.3] - 2026-12-09

### Changed

- Promote the published 0.3.2 source and the current documentation to the main branch.
- Retain the tested MCP v1 schema, declared runtime dependencies and shared SciTeX logging.
- Pin the main-branch CLA workflow and forward only its declared signature credential.

## [0.3.2] - 2026-12-03

0.3.1 was tagged but never reached PyPI. Its release run failed at checkout
(`no submodule mapping found in .gitmodules for path 'externals/LuxTTS'`) and
in the SIF jobs (`mkdir: cannot create directory '/data': Permission denied`).
0.3.2 ships the 0.3.1 changes listed below, plus these fixes.

### Fixed
- STT: report speech-to-text setup failures instead of hiding them (#52).
- STT: request native language detection when the language is `None` (#53).
- Repository: remove the orphan `externals/LuxTTS` gitlink, which had no
  `.gitmodules` entry. The luxtts backend installs LuxTTS with pip (#55).
- Release CI: test, build and publish run through the shared
  `scitex-ai/.github` sif-exec action. Job scratch goes under `RUNNER_TEMP`, and
  the CI SIF is pinned by path and SHA256 (#56).

## [0.3.1] - 2026-10-08

Vendored shell completion as drop-in module (contract v1, PR #50):
stdlib+click only, in-process script generation, atomic+idempotent
drop-in write, never touches rc files. Pin `mcp>=1.0,<2`
(`_mcp/tool_schemas.py` builds the v1 `inputSchema` field; mcp 2.x
renamed the schema surface). Clear pre-existing PS-233/PS-220/PS-140
audit errors.

## [0.3.0]

### Added

- **system-deps**: declare scitex-audio's OS-level apt dependencies
  (`ffmpeg`, `portaudio19-dev`) via the `scitex_dev.system_deps`
  entry-point so `scitex-dev ecosystem system-deps` federates them at
  container-build time instead of hardcoding the apt list. Adds the
  `scitex-audio dev system-deps list|install` verb-group (install is
  BUILD-time/root; dry-run by default).

## [0.2.13]

### Fixed

- **mcp**: align MCP tools 1:1 with public Python API (audit §6
  parity). Adds missing tool wrappers and removes orphaned ones so
  `scitex-dev ecosystem audit-mcp-tools scitex-audio` is clean.
- **relay**: correct `RelayClient.is_available()` reachability check —
  it no longer reports available against an unresponsive endpoint.
- **state-dir**: write ephemeral artifacts under
  `<scitex-dir>/audio/runtime/` carve-out so they are excluded from
  the user-data state directory.

### Changed

- **tests**: complete de-mock pass across handlers / tts / cli /
  engines / lock / relay; drives `scitex-dev ecosystem audit-all
  scitex-audio` PA-306 + PA-307 violations to 0. Production now
  exposes injectable seams (`engine=` on `SystemTTS`, `runner=` on
  `_play_audio`, `lock_file=` on `acquire_audio_lock`) so tests run
  against real collaborators without `unittest.mock`.
- **cli**: split oversized `_cli/_main.py` into per-command modules
  under `_cli/_commands/` (later consolidated back); tests rewritten
  to exercise the command surface directly.
- **ci(docs)**: make the `_sphinx_html` commit-back step non-fatal
  so a sphinx-out hiccup never blocks a release.
- **ci(codecov)**: disable PR comments to stop email noise.

## [0.2.10]

- Initial CHANGELOG entry — see git log for prior history.
