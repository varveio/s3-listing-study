"""Check a staged SeekParquet dataset against its own manifest.

One check, run in two places: ``replay_fixture`` calls it before printing a
dataset's ``fixture_sha256``, and job staging runs this file's source, as is,
under the staging image's bundled interpreter (it imports nothing outside the
standard library for that reason). A dataset that passes here passes there.

A dataset is accepted only as a listing's first, whole snapshot, which is what
the Go replay server serves from ``manifest.json`` (Swath v0.6.0
``reader/snapshot.go`` ``checkInitial``): refresh lineage
(``extensions.swath.initial_manifest_sha256`` or ``refreshed_ranges``) and
sliced parts (``first_row``/``file_rows``, a part that serves only some of its
file's rows) are refused, so the served listing is every row of every part.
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


def manifest_parts(manifest: object) -> list[dict[str, object]]:
    """The manifest's parts, refused unless each is a whole ``data/`` file with a digest."""
    if not isinstance(manifest, dict) or manifest.get("format") != "seekparquet":
        raise ManifestError("fixture manifest is not a SeekParquet manifest")
    extensions = manifest.get("extensions")
    swath = extensions.get("swath") if isinstance(extensions, dict) else None
    if isinstance(swath, dict) and any(key in swath for key in LINEAGE_KEYS):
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
        if any(key in part for key in SLICE_KEYS):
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


def verify_dataset(root: str) -> list[dict[str, object]]:
    """Check ``root``'s manifest and every part it names; return the parts."""
    manifest_path = os.path.join(root, MANIFEST_NAME)
    _regular(manifest_path)
    with open(manifest_path, "rb") as source:
        try:
            manifest = json.load(source)
        except json.JSONDecodeError as exc:
            raise ManifestError(f"fixture manifest is not JSON: {exc}") from None
    parts = manifest_parts(manifest)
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
    return parts


def main(argv: list[str]) -> int:
    """``list ROOT_URI DIR`` prints each part's URI; ``verify DIR`` checks the staged dataset."""
    try:
        if argv[0] == "list":
            root_uri, directory = argv[1], argv[2]
            _regular(os.path.join(directory, MANIFEST_NAME))
            with open(os.path.join(directory, MANIFEST_NAME), "rb") as source:
                parts = manifest_parts(json.load(source))
            print("\n".join(root_uri + str(part["path"]) for part in parts))
            return 0
        if argv[0] == "verify":
            print(f"seekparquet fixture verified: {len(verify_dataset(argv[1]))} part(s)")
            return 0
    except (ManifestError, OSError, ValueError) as exc:
        print(f"seekparquet fixture refused: {exc}", file=sys.stderr)
        return 1
    print("usage: list ROOT_URI DIR | verify DIR", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
