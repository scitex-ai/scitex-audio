#!/usr/bin/env python3
"""Deterministic, key-safe, artifact-verifiable TTS helpers.

Private Beta video pipeline contract:

- **Deterministic**: the same ``(backend, text, voice, params)`` tuple
  always yields the same request fingerprint and the same manifest.
  Fingerprints are SHA-256 over canonical JSON (sorted keys, compact
  separators), so key order and formatting can never drift.
- **Key-safe**: manifests, filenames, errors, and ``repr()`` never carry
  credential values. Only a boolean presence flag is ever exposed.
- **Testable**: every helper here is pure/offline. Engines expose
  ``describe_request(text)`` (pure) plus ``synthesize_with_manifest()``
  (single I/O seam), so tests never need network or API keys.
- **Artifact-verifiable**: ``synthesize_with_manifest()`` writes audio +
  a ``.json`` sidecar; ``verify_artifact()`` re-hashes the audio and
  re-derives the fingerprint from the manifest's own parameters.

Nothing in this module reads, prints, or persists credentials.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

__all__ = [
    "MANIFEST_SCHEMA",
    "REQUEST_SCHEMA",
    "REDACTED",
    "SECRET_KEY_SUBSTRINGS",
    "canonical_json",
    "sha256_bytes",
    "sha256_file",
    "sha256_text",
    "request_fingerprint",
    "deterministic_filename",
    "describe_request",
    "build_manifest",
    "write_manifest",
    "read_manifest",
    "verify_artifact",
    "contains_secret",
    "redacted_presence",
    "utc_now_iso",
]

MANIFEST_SCHEMA = "scitex-audio.tts-manifest.v1"
REQUEST_SCHEMA = "scitex-audio.tts-request.v1"

#: Placeholder shown wherever a credential would otherwise appear.
REDACTED = "***REDACTED***"

#: Case-insensitive substrings marking a mapping key as secret-bearing.
SECRET_KEY_SUBSTRINGS = ("api_key", "apikey", "secret", "token", "password")


def utc_now_iso() -> str:
    """Current UTC time as ``YYYY-MM-DDTHH:MM:SSZ``."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical_json(obj: Any) -> str:
    """Serialize ``obj`` deterministically (sorted keys, compact)."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_bytes(data: bytes) -> str:
    """Hex SHA-256 of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    """Hex SHA-256 of UTF-8 ``text`` (exact bytes, no normalization)."""
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: str | Path) -> str:
    """Hex SHA-256 of a file's bytes."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def redacted_presence(value: Any) -> str | None:
    """Presence flag for a credential: redacted marker or ``None``.

    Never returns the credential value itself.
    """
    return REDACTED if value else None


def contains_secret(obj: Any) -> bool:
    """True if any mapping key in ``obj`` looks secret-bearing.

    Recurses into dicts/lists. Used as a guard before persisting
    manifests and in tests asserting key-safety.
    """
    if isinstance(obj, Mapping):
        for key, value in obj.items():
            lowered = str(key).lower()
            if any(sub in lowered for sub in SECRET_KEY_SUBSTRINGS):
                return True
            if contains_secret(value):
                return True
        return False
    if isinstance(obj, (list, tuple)):
        return any(contains_secret(item) for item in obj)
    return False


def describe_request(
    backend: str,
    text: str,
    voice_id: str | None,
    params: Mapping[str, Any],
) -> dict:
    """Build the canonical request description (pure, no I/O, no secrets).

    Raises ``ValueError`` if ``params`` carries secret-bearing keys —
    fail closed rather than fingerprint a credential into an artifact.
    """
    params_dict = dict(params)
    if contains_secret(params_dict):
        raise ValueError("describe_request params must not contain credentials")
    return {
        "schema": REQUEST_SCHEMA,
        "backend": backend,
        "text_sha256": sha256_text(text),
        "text_chars": len(text),
        "voice_id": voice_id,
        "params": params_dict,
    }


def request_fingerprint(description: Mapping[str, Any]) -> str:
    """Stable fingerprint for a request description (hex SHA-256)."""
    return sha256_bytes(canonical_json(dict(description)).encode("utf-8"))


def deterministic_filename(backend: str, fingerprint: str, ext: str) -> str:
    """Stable artifact stem: ``{backend}-{fingerprint[:16]}.{ext}``."""
    safe_backend = "".join(c if c.isalnum() else "-" for c in backend).strip("-")
    clean_ext = ext.lstrip(".").lower() or "mp3"
    return f"{safe_backend}-{fingerprint[:16]}.{clean_ext}"


def build_manifest(
    backend: str,
    text: str,
    voice_id: str | None,
    params: Mapping[str, Any],
    audio_path: str | Path,
    engine_version: str | None = None,
    created_utc: str | None = None,
) -> dict:
    """Build a verifiable manifest for a synthesized artifact.

    The manifest stores hashes and parameters — never credentials and
    never the source text itself (only its hash + length).
    """
    audio_path = Path(audio_path)
    description = describe_request(backend, text, voice_id, params)
    fingerprint = request_fingerprint(description)
    if contains_secret(description):
        raise ValueError("manifest must not contain credentials")
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "backend": backend,
        "fingerprint": fingerprint,
        "request": description,
        "output": {
            "filename": audio_path.name,
            "sha256": sha256_file(audio_path),
            "bytes": audio_path.stat().st_size,
        },
        "engine_version": engine_version,
        "created_utc": created_utc or utc_now_iso(),
    }
    if contains_secret(manifest):
        raise ValueError("manifest must not contain credentials")
    return manifest


def write_manifest(manifest: Mapping[str, Any], path: str | Path) -> Path:
    """Write ``manifest`` as sorted, indented JSON. Refuses secrets."""
    if contains_secret(manifest):
        raise ValueError("refusing to persist a manifest containing credentials")
    out = Path(path)
    out.write_text(
        json.dumps(dict(manifest), indent=2, sort_keys=True, ensure_ascii=True) + "\n",
        encoding="utf-8",
    )
    return out


def read_manifest(path: str | Path) -> dict:
    """Read a manifest written by :func:`write_manifest`."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def verify_artifact(audio_path: str | Path, manifest_path: str | Path) -> dict:
    """Verify an audio artifact against its manifest (offline).

    Returns ``{"ok": bool, "errors": [...], "checks": {...}}``. Never
    raises for mismatches — only for unreadable files.
    """
    errors: list[str] = []
    checks: dict[str, Any] = {}
    audio_path = Path(audio_path)
    manifest_path = Path(manifest_path)

    try:
        manifest = read_manifest(manifest_path)
    except (OSError, ValueError) as exc:
        return {"ok": False, "errors": [f"unreadable manifest: {exc}"], "checks": {}}

    if manifest.get("schema") != MANIFEST_SCHEMA:
        errors.append(f"unexpected schema: {manifest.get('schema')!r}")

    request = manifest.get("request", {})
    expected_fp = manifest.get("fingerprint")
    recomputed_fp = None
    try:
        recomputed_fp = request_fingerprint(request)
    except (TypeError, ValueError) as exc:
        errors.append(f"unfingerprintable request: {exc}")
    checks["fingerprint_match"] = (
        recomputed_fp == expected_fp if recomputed_fp is not None else False
    )
    if recomputed_fp is not None and recomputed_fp != expected_fp:
        errors.append("fingerprint mismatch: manifest request != manifest fingerprint")

    if not audio_path.exists():
        errors.append(f"audio file missing: {audio_path}")
        checks["sha256_match"] = False
        checks["size_match"] = False
        return {"ok": False, "errors": errors, "checks": checks}

    output = manifest.get("output", {})
    actual_sha = sha256_file(audio_path)
    checks["sha256_match"] = actual_sha == output.get("sha256")
    if not checks["sha256_match"]:
        errors.append(
            f"sha256 mismatch: audio={actual_sha[:16]}… manifest={str(output.get('sha256'))[:16]}…"
        )
    actual_size = audio_path.stat().st_size
    checks["size_match"] = actual_size == output.get("bytes")
    if not checks["size_match"]:
        errors.append(f"size mismatch: audio={actual_size} manifest={output.get('bytes')}")
    if output.get("filename") != audio_path.name:
        errors.append(
            f"filename mismatch: audio={audio_path.name} manifest={output.get('filename')}"
        )
        checks["filename_match"] = False
    else:
        checks["filename_match"] = True
    if contains_secret(manifest):
        errors.append("manifest contains secret-bearing keys")
        checks["key_safe"] = False
    else:
        checks["key_safe"] = True

    return {"ok": not errors, "errors": errors, "checks": checks}


# EOF
