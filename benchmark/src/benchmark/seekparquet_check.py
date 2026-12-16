"""Check a staged SeekParquet dataset against its own manifest.

One check, run in two places: ``replay_fixture`` calls it before printing a
dataset's ``fixture_sha256``, and job staging runs this file's source, as is,
under the staging image's bundled interpreter (it imports nothing outside the
standard library for that reason). A dataset that passes here passes there.

Accepting only a listing's whole first snapshot is a restriction of this
harness, not the server's: the Go replay store opens a dataset with
SeekParquet's ``OpenDataset`` (swath v0.6.0 ``internal/replay/store/seek.go``)
and does not apply Swath's own ``checkInitial`` (``reader/snapshot.go``). The
harness refuses refresh lineage (``extensions.swath.initial_manifest_sha256``
or ``refreshed_ranges``, under any letter case, since Swath decodes them with
Go's case-insensitive JSON matching, ``reader/metadata.go``) and sliced parts
(``first_row``/``file_rows``). Such layouts can select rows other than every row
of every listed file (a sliced entry may also select every row); refusing them
keeps a staged dataset's identity equal to the rows its whole files hold.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys

MANIFEST_NAME = "manifest.json"
PART_PATH = re.compile(r"data/[A-Za-z0-9._-]+\.parquet")
LINEAGE_KEYS = ("initial_manifest_sha256", "refreshed_ranges")
SLICE_KEYS = ("first_row", "file_rows")
_HEX64 = re.compile(r"[0-9a-f]{64}")


class ManifestError(ValueError):
    """The dataset is not one whole, first-snapshot SeekParquet dataset."""


def _folded(key: object) -> str:
    """A JSON member name as Go's case-insensitive matching compares it."""
    return key.casefold() if isinstance(key, str) else ""


def manifest_parts(manifest: object) -> list[dict[str, object]]:
    """The manifest's parts, refused unless each is a whole ``data/`` file with a digest."""
    if not isinstance(manifest, dict) or manifest.get("format") != "seekparquet":
        raise ManifestError("fixture manifest is not a SeekParquet manifest")
    extensions = manifest.get("extensions")
    swath = extensions.get("swath") if isinstance(extensions, dict) else None
    if isinstance(swath, dict) and any(_folded(key) in LINEAGE_KEYS for key in swath):
        raise ManifestError("fixture manifest is a refreshed snapshot, not a first one")
    parts = manifest.get("parts")
    if not isinstance(parts, list) or not parts:
        raise ManifestError("fixture manifest names no parts")
    names: set[str] = set()
    for part in parts:
        if not isinstance(part, dict):
            raise ManifestError("fixture manifest part is not an object")
        path = part.get("path")
        if not isinstance(path, str) or PART_PATH.fullmatch(path) is None:
            raise ManifestError(f"fixture manifest part path is not data/<name>.parquet: {path!r}")
        if any(_folded(key) in SLICE_KEYS for key in part):
            raise ManifestError(f"fixture manifest part {path} is sliced")
        size, digest = part.get("bytes"), part.get("sha256")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ManifestError(f"fixture manifest part {path} has no byte count")
        if not isinstance(digest, str) or _HEX64.fullmatch(digest) is None:
            raise ManifestError(f"fixture manifest part {path} has no sha256")
        if path in names:
            raise ManifestError(f"fixture manifest names {path} twice")
        names.add(path)
    return parts


def _regular(path: str) -> None:
    if os.path.islink(path) or not os.path.isfile(path):
        raise ManifestError(f"{path} is not a regular file")


def _read_manifest(root: str) -> bytes:
    """The manifest's bytes, read once, from a dataset root that is a real directory."""
    if os.path.islink(root.rstrip(os.sep) or root) or not os.path.isdir(root):
        raise ManifestError(f"{root} is not a directory")
    manifest_path = os.path.join(root, MANIFEST_NAME)
    _regular(manifest_path)
    with open(manifest_path, "rb") as source:
        return source.read()


def _parse(raw: bytes) -> list[dict[str, object]]:
    try:
        manifest = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ManifestError(f"fixture manifest is not JSON: {exc}") from None
    return manifest_parts(manifest)


def verify_dataset(root: str) -> tuple[str, list[dict[str, object]]]:
    """Check ``root``'s manifest and every part it names.

    Returns the SHA-256 of the exact manifest bytes that were checked, and the
    parts, so a caller's digest can never belong to a different manifest.
    """
    raw = _read_manifest(root)
    parts = _parse(raw)
    data = os.path.join(root, "data")
    if os.path.islink(data) or not os.path.isdir(data):
        raise ManifestError(f"{data} is not a directory")
    staged = sorted("data/" + name for name in os.listdir(data) if name.endswith(".parquet"))
    if staged != sorted(str(part["path"]) for part in parts):
        raise ManifestError(f"staged data/ parts differ from the manifest: {staged!r}")
    for part in parts:
        path = os.path.join(root, str(part["path"]))
        _regular(path)
        digest = hashlib.sha256()
        with open(path, "rb") as source:
            for chunk in iter(lambda: source.read(1 << 20), b""):
                digest.update(chunk)
        if os.path.getsize(path) != part["bytes"] or digest.hexdigest() != part["sha256"]:
            raise ManifestError(f"fixture part {part['path']} does not match its manifest entry")
    return hashlib.sha256(raw).hexdigest(), parts


def main(argv: list[str]) -> int:
    """``list ROOT_URI DIR`` prints each part's URI; ``verify DIR`` checks the staged dataset."""
    try:
        if argv[0] == "list":
            root_uri, directory = argv[1], argv[2]
            parts = _parse(_read_manifest(directory))
            print("\n".join(root_uri + str(part["path"]) for part in parts))
            return 0
        if argv[0] == "verify":
            _digest, parts = verify_dataset(argv[1])
            print(f"seekparquet fixture verified: {len(parts)} part(s)")
            return 0
    except (ManifestError, OSError, ValueError) as exc:
        print(f"seekparquet fixture refused: {exc}", file=sys.stderr)
        return 1
    print("usage: list ROOT_URI DIR | verify DIR", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
