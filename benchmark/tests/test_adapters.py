"""Conformance and coverage for the ``normalize.py`` adapters.

* **Conformance** — does the adapter's output satisfy contract v2 at all? Answered
  offline from synthetic rows, so it holds on a checkout with no data directory
  and states the bar a future port is held to.
* **Coverage** — which committed payloads exist per tool, and which declared modes
  no payload reaches. Answered by :mod:`tests.adapters.equivalence`.

Current assurance has two independent parts: synthetic fixtures exercise every
declared mode against contract v2, while ``EXPECTED_PAYLOADS`` and
``unexercised_modes`` pin the historical corpus denominator and its reachability.
A retired predecessor additionally replayed committed verdicts byte for byte;
that is historical port evidence, not a current test path.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import pytest

from benchmark import adapters as harness_adapters
from benchmark.adapters import AdapterError
from benchmark.runtime import duckdb_adapter
from benchmark.runtime.contract import FIELD_COUNT, MTIME_RE, ContractViolation, Record, parse_line
from benchmark.runtime.duckdb_adapter import emit_result, existing_input_path
from benchmark.runtime.normalizer_cli import mapped_input
from tests.adapters.equivalence import (
    corpus_shortfall,
    load_adapter,
    repo_root,
    unexercised_modes,
)

PORTED = (
    "aws-cli",
    "daft",
    "datachain",
    "disky",
    "minio-mc",
    "obstore",
    "ps3",
    "rclone",
    "s3-fast-list",
    "s3kor",
    "s3p",
    "s4cmd",
    "s5cmd",
    "s7cmd",
    "swath",
)


def read_records(stream: io.BytesIO) -> Iterator[Record]:
    for line_number, raw in enumerate(stream, start=1):
        yield parse_line(raw.removesuffix(b"\n"), line_number=line_number)


# Modes an adapter declares that NO committed payload reaches. Pinned per tool
# rather than asserted empty, because for four tools it is not empty and saying so
# is the point: `unexercised_modes` names them, and the equivalence run says
# nothing about them however green it is. `ls-long`, `du` and `list-versions` were
# never smoked; `shallow` and `show-directory` are s4cmd modes whose only campaign
# was blocked at auth. A mode LEAVING this map means coverage arrived; a mode
# joining it means the equivalence run quietly stopped judging that mode, and the
# port of it now rests on its FIXTURES entry alone.
# Modes whose output is a DIRECTORY dataset, not a stream. They take no stdin,
# so the stdin-payload fixture harness cannot express them; they are exercised
# through a published native/ directory instead.
# The retired Java Swath capsule's four dataset modes were the earlier entries;
# it is no longer a registered subject.
DATASET_MODES: set[tuple[str, str]] = {
    ("swath", "list-dataset"),
    ("datachain", "read-storage-snapshot"),
    ("disky", "adaptive"),
    ("disky", "serial"),
}

UNEXERCISED = {
    # Observations only (receipts/observations-v0.7.26): no run.meta payload.
    "daft": {"glob-jsonl"},
    "ps3": {"list-versions"},
    # The hinted mode's first live run (c-2026-08-17-large, noaa-rtma-pds)
    # postdates the committed corpus; no committed payload reaches it yet.
    "s3-fast-list": {"list-hinted", "list-hinted-fixture"},
    "s3p": {"ls-long"},
    # These modes were added from the IDC directory-marker diagnosis and have
    # parser fixtures below, but no committed raw campaign product yet.
    "rclone": {"recursive-walk-with-dirs"},
    "s4cmd": {"du", "shallow", "show-directory"},
    "s5cmd": {
        "recursive-with-dirs",
        "fanout-with-dirs",
        "fanout-fixture-with-dirs",
    },
    # Streaming one-line output is new campaign coverage and has no committed
    # raw product in the capsule's immutable groundwork corpus yet.
    "s7cmd": {"recursive-one-nosort"},
    # Observations only (receipts/observations-v0.6.0): no run.meta payload.
    "swath": {"list-tsv", "list-tsv-zst", "list-dataset"},
    # Observations only (receipts/observations-v0.12.1): no run.meta payload.
    "obstore": {"stream-jsonl"},
    # Observations only (receipts/observations-0.63.4): no run.meta payload.
    "datachain": {"list-storage-tsv", "read-storage-snapshot"},
    # Observations only (receipts/observations-1e0b516): no run.meta payload.
    "disky": {"adaptive", "serial"},
}

# A mode whose input is a BINARY stream, where a lone newline is not an empty
# listing but a corrupt payload. Only a 0-byte stream means "zero objects" for
# s3-fast-list, and the adapter refuses the newline — see
# `test_a_newline_only_parquet_stream_is_refused`, which pins that half.
# A mode whose product, read from a file, must sit in its sink beside the run
# report: an empty stray file outside one is refused, while stdin has no sink to
# look in. Its sink-bound behaviour is in the swath agreement tests below.
SINK_BOUND_MODES = {("swath", "list-tsv-zst")}

BINARY_MODES = {
    ("s3-fast-list", "list"),
    ("s3-fast-list", "list-hinted"),
    ("s3-fast-list", "list-hinted-fixture"),
    # A Zstandard file: 0 bytes is an empty listing, a lone newline is corrupt.
    ("swath", "list-tsv-zst"),
}

REPO = repo_root()

# Real v0.6.0 output, kept as an observation by the capsule (see its
# `observation.md`): the products every swath fixture below is read from.
SWATH_OBSERVED = REPO / "tools/swath/receipts/observations-v0.6.0/adapter-modes"
# The observed dataset's one part, whose size a refusal message names.
SWATH_PART_BYTES = (
    (SWATH_OBSERVED / "list-dataset/native/listing/data/part-00000.parquet").stat().st_size
)
SWATH_KEYS = [
    json.loads(line).encode("utf-8")
    for line in (SWATH_OBSERVED / "keys.jsonl").read_text().splitlines()
]

# s3kor's `list` capability probe, whose selected stream is the panic it exited
# with — a payload the adapter refuses at its blank second line, before emit.
S3KOR_LIST_PROBE = "tools/s3kor/receipts/smoke/_capability/list/stderr.txt"

# One synthetic input per ported mode, in the tool's own raw output shape, plus
# the prefix a scoped run would have passed and the keys the adapter must
# reconstruct from it. The keys are the assertion that matters: a mode that
# prints path-relative names has to rebuild the full bucket key, and that
# reconstruction is the one piece of adapter logic no field check would catch.
FIXTURES: dict[tuple[str, str], tuple[bytes, str, list[bytes]]] = {
    ("aws-cli", "s3api-v2-text"): (
        b'a/b.csv\t12\t"deadbeef"\t2026-03-16T14:41:50+00:00\tSTANDARD\n'
        b'c.csv\t0\t"cafe"\t2026-03-16T14:41:51+0000\tGLACIER\n',
        "",
        [b"a/b.csv", b"c.csv"],
    ),
    ("aws-cli", "s3api-v1-text"): (
        b'a/b.csv\t12\t"deadbeef"\t2026-03-16T14:41:50+00:00\tSTANDARD\n',
        "",
        [b"a/b.csv"],
    ),
    ("aws-cli", "s3api-versions-text"): (
        b'a/b.csv\t12\t"deadbeef"\t2026-03-16T14:41:50+00:00\tSTANDARD\n',
        "",
        [b"a/b.csv"],
    ),
    ("aws-cli", "s3api-v2-remainder"): (
        b'index.html\t36822\t"0d68"\t2025-11-24T20:33:44+00:00\tSTANDARD\n',
        "",
        [b"index.html"],
    ),
    ("aws-cli", "s3api-v2-json"): (
        b'{"Contents":[{"Key":"a/b.csv","LastModified":"2026-03-16T14:41:50+00:00",'
        b'"ETag":"\\"deadbeef\\"","Size":12,"StorageClass":"STANDARD"},'
        b'{"Key":"c.csv","LastModified":"2026-03-16T14:41:51+00:00",'
        b'"ETag":"\\"cafe\\"","Size":0}]}',
        "",
        [b"a/b.csv", b"c.csv"],
    ),
    ("aws-cli", "s3api-v2-delimiter"): (
        b'{"CommonPrefixes":[{"Prefix":"a/"}],'
        b'"Contents":[{"Key":"index.html","LastModified":"2025-11-24T20:33:44+00:00",'
        b'"ETag":"\\"0d68\\"","Size":36822,"StorageClass":"STANDARD"}]}',
        "",
        [b"a/", b"index.html"],
    ),
    ("aws-cli", "s3api-v2-yamlstream"): (
        b"- Contents:\n"
        b"  - ETag: '\"deadbeef\"'\n"
        b"    Key: a/b.csv\n"
        b"    LastModified: '2026-03-16T14:41:50+00:00'\n"
        b"    Size: 12\n"
        b"    StorageClass: STANDARD\n",
        "",
        [b"a/b.csv"],
    ),
    ("aws-cli", "s3-ls-recursive"): (
        b"2025-11-24 20:33:44      36822 index.html\n2026-03-16 14:05:58       4196 a/b.csv\n",
        "",
        [b"index.html", b"a/b.csv"],
    ),
    # A prefix that does not end in '/': only its directory portion may be
    # prepended, or key `foobar.txt` under prefix `foo` becomes `foofoobar.txt`.
    ("aws-cli", "s3-ls-delimiter"): (
        b"                           PRE 1981-2010/\n2025-11-24 20:33:44      36822 foobar.txt\n",
        "normals-hourly/foo",
        [b"normals-hourly/1981-2010/", b"normals-hourly/foobar.txt"],
    ),
    ("rclone", "recursive-fastlist"): (
        b'[\n{"Path":"access/A.csv","Size":18410,'
        b'"ModTime":"2026-03-16T15:01:21.000000000Z","IsDir":false,"Tier":"STANDARD"}\n]\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("rclone", "recursive-hierarchical"): (
        b'[\n{"Path":"access/A.csv","Size":18410,'
        b'"ModTime":"2026-03-16T15:01:21.000000000Z","IsDir":false,"Tier":"STANDARD"}\n]\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("rclone", "recursive-walk"): (
        b'[\n{"Path":"access/A.csv","Size":18410,'
        b'"ModTime":"2026-03-16T15:01:21.000000000Z","IsDir":false,"Tier":"STANDARD"}\n]\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("rclone", "recursive-walk-with-dirs"): (
        b'[\n{"Path":"access/A.csv","Size":18410,'
        b'"ModTime":"2026-03-16T15:01:21.000000000Z","IsDir":false,"Tier":"STANDARD"},\n'
        b'{"Path":"markers/empty","Size":0,'
        b'"ModTime":"2026-03-16T15:01:22.000000000Z","IsDir":true}\n]\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv", b"normals-hourly/markers/empty/"],
    ),
    ("rclone", "listv1"): (
        b'[\n{"Path":"access/A.csv","Size":18410,'
        b'"ModTime":"2026-03-16T15:01:21.000000000Z","IsDir":false,"Tier":"STANDARD"}\n]\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("rclone", "delimiter-shallow"): (
        b'[\n{"Path":"index.html","Size":36822,'
        b'"ModTime":"2025-11-24T20:33:44.000000000Z","IsDir":false,"Tier":"STANDARD"},\n'
        b'{"Path":"normals-daily","Size":0,'
        b'"ModTime":"2000-01-01T00:00:00.000000000Z","IsDir":true}\n]\n',
        "",
        [b"index.html", b"normals-daily/"],
    ),
    ("rclone", "lsf"): (
        b"1981-2010/access/A.csv;3184153\n",
        "normals-hourly/",
        [b"normals-hourly/1981-2010/access/A.csv"],
    ),
    # mc prints keys RELATIVE to the listed target, so a scoped run rebuilds them;
    # a folder row is a common prefix and exposes nothing but its key.
    ("minio-mc", "recursive-json"): (
        b'{"status":"success","type":"file","lastModified":"2026-03-16T14:41:50Z",'
        b'"size":3184153,"key":"access/A.csv","etag":"8f60","storageClass":"STANDARD"}\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("minio-mc", "shallow-json"): (
        b'{"status":"success","type":"file","lastModified":"2025-11-24T20:33:44Z",'
        b'"size":36822,"key":"index.html","etag":"0d68","storageClass":"STANDARD"}\n'
        b'{"status":"success","type":"folder","lastModified":"2026-07-17T12:27:45.460988405Z",'
        b'"size":0,"key":"normals-daily/","etag":""}\n',
        "",
        [b"index.html", b"normals-daily/"],
    ),
    ("minio-mc", "versions-json"): (
        b'{"status":"success","type":"file","lastModified":"2026-03-16T14:41:50Z",'
        b'"size":3184153,"key":"access/A.csv","etag":"8f60","versionId":"null",'
        b'"storageClass":"STANDARD"}\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    # `mc find` prints the ALIAS-prefixed absolute path, so the first two segments
    # come off and the scope prefix is NOT prepended.
    ("minio-mc", "find-json"): (
        b'{"status":"success","type":"","lastModified":"2026-03-16T14:41:50Z",'
        b'"size":3184153,"key":"s3/noaa-normals-pds/normals-hourly/access/A.csv","etag":""}\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("minio-mc", "find"): (
        b"s3/noaa-normals-pds/normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("minio-mc", "recursive"): (
        b"[2026-03-16 14:41:50 UTC] 3.0MiB STANDARD access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("minio-mc", "shallow"): (
        b"[2025-11-24 20:33:44 UTC]  36KiB STANDARD index.html\n"
        b"[2026-07-17 12:27:44 UTC]     0B normals-daily/\n",
        "",
        [b"index.html", b"normals-daily/"],
    ),
    # s5cmd's text `ls` prints paths RELATIVE to the query prefix; `--json` and
    # `--show-fullpath` print the absolute s3:// URL instead.
    ("s5cmd", "recursive"): (
        b"2026/03/16 14:05:58 STANDARD ff41               4196  1981-2010/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/1981-2010/access/A.csv"],
    ),
    ("s5cmd", "recursive-with-dirs"): (
        b"                                       DIR  markers/empty/\n"
        b"2026/03/16 14:05:58 STANDARD ff41               4196  1981-2010/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/markers/empty/", b"normals-hourly/1981-2010/access/A.csv"],
    ),
    ("s5cmd", "fanout-with-dirs"): (
        b"                                       DIR  markers/empty/\n"
        b"2026/03/16 14:05:58 STANDARD ff41               4196  1981-2010/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/markers/empty/", b"normals-hourly/1981-2010/access/A.csv"],
    ),
    ("s5cmd", "fanout-fixture-with-dirs"): (
        b"                                       DIR  markers/empty/\n"
        b"2026/03/16 14:05:58 STANDARD ff41               4196  1981-2010/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/markers/empty/", b"normals-hourly/1981-2010/access/A.csv"],
    ),
    ("s5cmd", "listv1"): (
        b"2026/03/16 14:05:58 STANDARD ff41               4196  1981-2010/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/1981-2010/access/A.csv"],
    ),
    ("s5cmd", "rootkeys"): (
        b"                                       DIR  normals-daily/\n"
        b"2025/11/24 20:33:44 STANDARD 0d68              36822  index.html\n",
        "",
        [b"index.html"],
    ),
    ("s5cmd", "allversions"): (
        b"2026/03/16 14:05:58 STANDARD ff41               4196  1981-2010/access/A.csv null\n",
        "normals-hourly/",
        [b"normals-hourly/1981-2010/access/A.csv"],
    ),
    ("s5cmd", "delimiter"): (
        b"                                       DIR  normals-daily/\n"
        b"2025/11/24 20:33:44 STANDARD 0d68              36822  index.html\n",
        "",
        [b"normals-daily/", b"index.html"],
    ),
    ("s5cmd", "fullpath"): (
        b"s3://noaa-normals-pds/normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s5cmd", "json"): (
        b'{"key":"s3://noaa-normals-pds/index.html","etag":"0d68",'
        b'"last_modified":"2025-11-24T20:33:44Z","type":"file","size":36822,'
        b'"storage_class":"STANDARD"}\n',
        "",
        [b"index.html"],
    ),
    # s7cmd's TSV column order is DATE SIZE STORAGE_CLASS ETAG [VERSION_ID] KEY;
    # the key is always the last field, and a PRE row carries only that.
    ("s7cmd", "recursive-tsv"): (
        b"2026-03-16T14:41:50Z\t3184153\tSTANDARD\t8f60\tnormals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s7cmd", "recursive-tsv-nosort"): (
        b"2026-03-16T14:41:50Z\t3184153\tSTANDARD\t8f60\tnormals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s7cmd", "all-versions"): (
        b"2026-03-16T14:41:50Z\t3184153\tSTANDARD\t8f60\tnull\tnormals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s7cmd", "max-depth"): (
        b"2025-11-24T20:33:44Z\t36822\tSTANDARD\t0d68\tindex.html\n\tPRE\t\t\tnormals-daily/\n",
        "",
        [b"index.html", b"normals-daily/"],
    ),
    ("s7cmd", "shallow-tsv"): (
        b"\tPRE\t\t\tnormals-hourly/1981-2010/\n",
        "normals-hourly/",
        [b"normals-hourly/1981-2010/"],
    ),
    ("s7cmd", "recursive-aligned"): (
        b"2026-03-16T14:41:50Z              3184153  normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s7cmd", "recursive-json"): (
        b'{"ETag":"\\"8f60\\"","Key":"normals-hourly/access/A.csv",'
        b'"LastModified":"2026-03-16T14:41:50Z","Size":3184153,"StorageClass":"STANDARD"}\n'
        b'{"Prefix":"normals-hourly/1981-2010/"}\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv", b"normals-hourly/1981-2010/"],
    ),
    ("s7cmd", "recursive-one"): (
        b"normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s7cmd", "recursive-one-nosort"): (
        b"normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    # s3p prints FULL keys in every mode. `summarize` is an aggregate report with
    # no per-object records, so it normalises to nothing.
    ("s3p", "ls"): (
        b"normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s3p", "ls-long"): (
        b"2026-03-16 14:41:50 3.0MB normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s3p", "ls-raw"): (
        b'{"Key":"normals-hourly/access/A.csv","LastModified":"2026-03-16T14:41:50.000Z",'
        b'"ETag":"\\"8f60\\"","Size":3184153,"StorageClass":"STANDARD"}\n',
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s3p", "summarize"): (b"Total objects: 1\nTotal size: 3184153\n", "normals-hourly/", []),
    # s4cmd prints an aligned "<mtime> <size> <name>" whose name is the absolute
    # s3:// URL. mtime is minute-precision, so it is unexposed; a DIR row is a
    # common prefix and carries no size either. `du` emits an aggregate.
    ("s4cmd", "recursive"): (
        b"2026-03-16 14:41       3184153  s3://noaa-normals-pds/normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s4cmd", "shallow"): (
        b"                           DIR  s3://noaa-normals-pds/normals-hourly/1981-2010/\n"
        b"2026-03-16 14:41       3184153  s3://noaa-normals-pds/normals-hourly/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/1981-2010/", b"normals-hourly/A.csv"],
    ),
    ("s4cmd", "show-directory"): (
        b"                           DIR  s3://noaa-normals-pds/normals-hourly/\n",
        "normals-hourly/",
        [b"normals-hourly/"],
    ),
    ("s4cmd", "du"): (b"3184153  s3://noaa-normals-pds/normals-hourly/\n", "normals-hourly/", []),
    # pS3 prints "Object: <LastModified> \t <size> \t <key>", the timestamp being a
    # Go time.Time rendered with %v.
    ("ps3", "list"): (
        b"Object: 2026-03-16 14:41:50 +0000 UTC \t   3184153 \t normals-hourly/access/A.csv\n",
        "",
        [b"normals-hourly/access/A.csv"],
    ),
    ("ps3", "list-versions"): (
        b"Object: 2026-03-16 14:41:50 +0000 UTC \t   3184153 \t normals-hourly/access/A.csv\n",
        "",
        [b"normals-hourly/access/A.csv"],
    ),
    # s3kor prints the whole key per line; `list-versions` puts a version id and
    # one space in front of it.
    ("s3kor", "list"): (
        b"normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
    ("s3kor", "list-versions"): (
        b"null normals-hourly/access/A.csv\n",
        "normals-hourly/",
        [b"normals-hourly/access/A.csv"],
    ),
}


@functools.cache
def parquet_payload() -> bytes:
    """s3-fast-list's Arrow schema as a one-row parquet file — a synthetic fixture.

    The only fixture that cannot be a byte literal: this tool emits parquet, so
    "one object listed" has to be written by a parquet writer. The schema is the
    tool's own (``s3-fast-list/src/utils.rs``), including the ``DiffFlag`` column
    the adapter ignores, and ``LastModified`` is Unix epoch SECONDS.
    """
    import duckdb

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "list.parquet"
        duckdb.connect().execute(
            f"""COPY (SELECT 'normals-hourly/access/A.csv' AS "Key",
                             3184153::UBIGINT AS "Size",
                             1773671510::UBIGINT AS "LastModified",
                             '8f60' AS "ETag",
                             0::UTINYINT AS "DiffFlag")
                TO '{path}' (FORMAT parquet)"""
        )
        return path.read_bytes()


# Swath v0.6.0 prints FULL keys; these are the real products of the observation.
FIXTURES[("swath", "list-tsv")] = (
    (SWATH_OBSERVED / "list-tsv/native/listing.tsv").read_bytes(),
    "",
    SWATH_KEYS,
)
FIXTURES[("swath", "list-tsv-zst")] = (
    (SWATH_OBSERVED / "list-tsv-zst/native/listing.tsv.zst").read_bytes(),
    "",
    SWATH_KEYS,
)

# Daft's launcher writes one {"path", "size"} object per row, the path being
# s3://<bucket>/<key> exactly as the SDK returned the key. Synthetic, in the
# launcher's own json.dumps spelling (ASCII-escaped): the keys a URL parser would
# rewrite -- a leading '/', a repeated '/', '#', '?', '%2F' -- and non-ASCII.
DAFT_KEYS = [
    "/lead",
    "a//b",
    "dir#1/f?x",
    "pct%2Fdir/k",
    "space dir/caf\u00e9/\U0001f600.txt",
    "nonzero-slash/",
    "x",
]
FIXTURES[("daft", "glob-jsonl")] = (
    "".join(
        json.dumps({"path": f"s3://bkt/{key}", "size": index}) + "\n"
        for index, key in enumerate(DAFT_KEYS)
    ).encode(),
    "",
    [key.encode("utf-8") for key in DAFT_KEYS],
)

# obstore 0.12.1's launcher output from the emulator observation: JSON lines,
# keys already through object_store's path parser, so the expected keys are the
# `path` members in the order the launcher wrote them.
OBSTORE_OBSERVED = REPO / "tools/obstore/receipts/observations-v0.12.1/emulator/listing.jsonl"
FIXTURES[("obstore", "stream-jsonl")] = (
    OBSTORE_OBSERVED.read_bytes(),
    "",
    [
        json.loads(line)["path"].encode("utf-8")
        for line in OBSTORE_OBSERVED.read_text(encoding="utf-8").splitlines()
    ],
)

# DataChain 0.63.4 through the study's launcher. The emulator observation's
# record holds the populated keys and sizes and the five slash-keys DataChain
# dropped; the stream is written here in the launcher's format from the keys it
# listed, with a stand-in ETag and time (the record keeps the observed stream
# by digest only).
DATACHAIN_RECORDS = REPO / "tools/datachain/receipts/observations-0.63.4"
DATACHAIN_RECORD = json.loads((DATACHAIN_RECORDS / "adapter-modes/summary.json").read_text())
DATACHAIN_DROPPED = {dropped["key"] for dropped in DATACHAIN_RECORD["dropped_by_rule"]}
DATACHAIN_OBJECTS = [
    (populated["key"], populated["size"])
    for populated in DATACHAIN_RECORD["populated"]
    if populated["key"] not in DATACHAIN_DROPPED
]
DATACHAIN_KEYS = sorted(key.encode("utf-8") for key, _ in DATACHAIN_OBJECTS)
DATACHAIN_STREAM_TIME = "2026-12-16T19:56:11+00:00"
DATACHAIN_STORED_TIME = "2026-12-16 19:56:11"


def datachain_etag(key: str) -> str:
    return hashlib.md5(key.encode("utf-8"), usedforsecurity=False).hexdigest()


def datachain_stream(objects: list[tuple[str, int]]) -> bytes:
    """What the launcher prints for these objects (build/datachain-list.py)."""
    lines = []
    for key, size in objects:
        escaped = (
            key.replace("\\", "\\\\").replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r")
        )
        lines.append(f"{escaped}\t{size}\t{datachain_etag(key)}\t{DATACHAIN_STREAM_TIME}\n")
    return "".join(lines).encode("utf-8")


FIXTURES[("datachain", "list-storage-tsv")] = (
    datachain_stream(DATACHAIN_OBJECTS),
    "",
    DATACHAIN_KEYS,
)

FIXTURES[("s3-fast-list", "list")] = (
    parquet_payload(),
    "normals-hourly/",
    [b"normals-hourly/access/A.csv"],
)
# The hinted mode emits the identical parquet through the identical writer —
# the hints only shape how the keyspace was walked — so one payload serves both.
FIXTURES[("s3-fast-list", "list-hinted")] = FIXTURES[("s3-fast-list", "list")]
FIXTURES[("s3-fast-list", "list-hinted-fixture")] = FIXTURES[("s3-fast-list", "list")]


def adapter_path(tool: str) -> Path:
    return REPO / "tools" / tool / "adapter" / "normalize.py"


def run(tool: str, mode: str, prefix: str, payload: bytes) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(adapter_path(tool)), mode, prefix],
        input=payload,
        capture_output=True,
        check=False,
    )


@pytest.mark.parametrize("tool", PORTED)
def test_adapter_is_an_executable_the_verifier_can_invoke(tool: str) -> None:
    """The verifier refuses a ``--normalize`` that is not executable (`verify/cli.py`)."""
    path = adapter_path(tool)
    assert path.is_file()
    assert path.stat().st_mode & 0o111
    assert path.read_bytes().startswith(b"#!")


@pytest.mark.parametrize("tool", PORTED)
def test_normalizer_has_standard_help(tool: str) -> None:
    done = subprocess.run([str(adapter_path(tool)), "--help"], capture_output=True, check=False)
    assert done.returncode == 0
    assert b"usage:" in done.stdout


@pytest.mark.parametrize("tool", PORTED)
def test_every_declared_mode_has_a_fixture(tool: str) -> None:
    declared = set(load_adapter(REPO, tool).MODES)
    declared -= {mode for fixture_tool, mode in DATASET_MODES if fixture_tool == tool}
    covered = {adapter_mode for adapter_tool, adapter_mode in FIXTURES if adapter_tool == tool}
    assert declared == covered


@pytest.mark.parametrize(("tool", "mode"), sorted(FIXTURES))
def test_output_conforms_to_contract_v2(tool: str, mode: str) -> None:
    payload, prefix, expected_keys = FIXTURES[(tool, mode)]
    done = run(tool, mode, prefix, payload)
    assert done.returncode == 0, done.stderr
    if not expected_keys:
        # A listing-REQUEST mode with no per-object output — s3p's `summarize`
        # and s4cmd's `du` both emit an aggregate report. Nothing to verify
        # against the manifest is the mode's contract, not a shortfall.
        assert done.stdout == b""
        return

    lines = done.stdout.split(b"\n")
    assert lines.pop() == b"", "every record ends in the record separator"
    assert lines, "the fixture produces at least one record"
    for line in lines:
        assert len(line.split(b"\t")) == FIELD_COUNT

    records = list(read_records(io.BytesIO(done.stdout)))
    assert [record.key for record in records] == expected_keys
    for record in records:
        if record.etag is not None:
            assert '"' not in record.etag
        if record.mtime is not None:
            assert MTIME_RE.fullmatch(record.mtime)
            assert record.mtime.endswith("Z")
        if record.size is not None:
            assert record.size.isdigit()


@pytest.mark.parametrize(("tool", "mode"), sorted(FIXTURES))
def test_count_rows_matches_explicit_normalization_without_constructing_records(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tool: str, mode: str
) -> None:
    payload, prefix, _expected_keys = FIXTURES[(tool, mode)]
    normalized = run(tool, mode, prefix, payload)
    assert normalized.returncode == 0, normalized.stderr
    expected = len(normalized.stdout.splitlines())

    adapter = load_adapter(REPO, tool)

    def forbidden(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("count-only path crossed the contract emit boundary")

    monkeypatch.setattr(duckdb_adapter, "Record", forbidden)
    for emit_name in ("emit_result", "emit"):
        if hasattr(adapter, emit_name):
            monkeypatch.setattr(adapter, emit_name, forbidden)
    assert adapter.count_rows(payload, mode, prefix=prefix) == expected

    raw = tmp_path / "stdout.raw"
    raw.write_bytes(payload)
    with existing_input_path(str(raw)), mapped_input(str(raw)) as file_data:
        assert adapter.count_rows(file_data, mode, prefix=prefix) == expected


def test_large_line_count_uses_the_binary_chunked_reader() -> None:
    rows = 250_000
    adapter = load_adapter(REPO, "s3kor")
    assert adapter.count_rows(b"object\n" * rows, "list") == rows


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (b"", [b""]),
        (b"\n", [b"", b""]),
        (b"a", [b"a"]),
        (b"a\n", [b"a", b""]),
        (b"a\n\n", [b"a", b"", b""]),
        (b"a\x00b\nc", [b"a\x00b", b"c"]),
    ],
)
def test_binary_line_iterator_preserves_split_framing_across_chunks(
    payload: bytes, expected: list[bytes]
) -> None:
    assert list(duckdb_adapter.iter_lf_lines(payload, chunk_size=2)) == expected
    assert list(duckdb_adapter.iter_lf_lines(io.BytesIO(payload), chunk_size=2)) == expected


@pytest.mark.parametrize(
    ("tool", "mode", "payload"),
    [
        ("s3kor", "list", b"a\x00b\n"),
        ("s3p", "ls", b"a\x00b\n"),
        ("rclone", "lsf", b"a\x00b;1\n"),
        ("s7cmd", "recursive-one", b"a\x00b\n"),
        ("s7cmd", "recursive-one-nosort", b"a\x00b\n"),
    ],
)
def test_binary_line_counts_match_normalization_for_nul_keys(
    tool: str, mode: str, payload: bytes
) -> None:
    normalized = run(tool, mode, "", payload)
    assert normalized.returncode == 0, normalized.stderr
    adapter = load_adapter(REPO, tool)
    assert adapter.count_rows(payload, mode) == len(normalized.stdout.splitlines()) == 1


def test_line_count_predicates_preserve_leading_tab_before_field_split() -> None:
    payload = b"\ta b c\n"
    normalized = run("s3p", "ls-long", "", payload)
    assert normalized.returncode == 0, normalized.stderr
    assert len(normalized.stdout.splitlines()) == 1
    assert load_adapter(REPO, "s3p").count_rows(payload, "ls-long") == 1

    # s5cmd's SQL similarly trims spaces, not tabs, before deciding whether the
    # first field is DIR. Count the selected native relation directly because
    # this deliberately malformed short row has no five-field record to emit.
    s5cmd = load_adapter(REPO, "s5cmd")
    with duckdb_adapter.staged(b"\tDIR prefix/\n") as path:
        selected = duckdb_adapter.count_query(
            duckdb_adapter.connect(), s5cmd.QUERIES["recursive"], {"path": path, "pfx": ""}
        )
    assert selected == 1
    assert s5cmd.count_rows(b"\tDIR prefix/\n", "recursive") == selected


class TinyReader(io.BytesIO):
    def read(self, size: int | None = -1) -> bytes:
        return super().read(3 if size is None or size < 0 else min(size, 3))


def test_aws_json_counts_selected_arrays_across_tokens_and_chunk_boundaries() -> None:
    payload = (
        b'{"Noise":"\\"Contents\\":[{},] and [,] and CommonPrefixes",'
        b'"Contents":[{"Key":"a,[]\\""},{"nested":[1,2,{"x":"CommonPrefixes"}]}],'
        b'"CommonPrefixes":[{"Prefix":"a/"},{"Prefix":"b/"}]}'
    )
    adapter = load_adapter(REPO, "aws-cli")
    assert adapter.count_rows(TinyReader(payload), "s3api-v2-json") == 2
    assert adapter.count_rows(TinyReader(payload), "s3api-v2-delimiter") == 4


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (b"{}", 0),
        (b'{"Contents":null}', 0),
        (b'{"Contents":[]}', 0),
        (b'{"Other":[],"CommonPrefixes":null}', 0),
    ],
)
def test_aws_json_count_accepts_empty_null_and_missing_arrays(
    payload: bytes, expected: int
) -> None:
    adapter = load_adapter(REPO, "aws-cli")
    assert adapter.count_rows(payload, "s3api-v2-delimiter") == expected


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b'{"Contents":[}',
        b'{"Contents":[{}] trailing}',
        b'{"Contents":"not-an-array"}',
        b'{"Contents":[],"Contents":[]}',
        b'{"Contents":[1]}',
        b'{"Contents":[{"Key":"unterminated}]}',
        b'{"Contents":[{"Key","a"}]}',
    ],
)
def test_aws_json_count_rejects_malformed_or_wrong_shaped_payloads(payload: bytes) -> None:
    adapter = load_adapter(REPO, "aws-cli")
    with pytest.raises(ValueError):
        adapter.count_rows(payload, "s3api-v2-json")


def test_aws_json_count_uses_the_required_c_backend() -> None:
    from ijson.backends import yajl2_c

    assert yajl2_c.backend == "yajl2_c"


def test_aws_yaml_count_tracks_only_contents_items_across_pages_and_documents() -> None:
    payload = (
        b"---\n"
        b"- Contents:\n"
        b"  - Key: one\n"
        b"    Note: '  - not an item'\n"
        b"  - Key: two\n"
        b"  OtherList:\n"
        b"    - ignored\n"
        b"- Other:\n"
        b"  - Key: ignored\n"
        b"- Contents: []\n"
        b"---\n"
        b"Contents:\n"
        b"- Key: three\n"
        b"  Note: Contents: [not structural]\n"
        b"Other: value\n"
    )
    adapter = load_adapter(REPO, "aws-cli")
    assert adapter.count_rows(TinyReader(payload), "s3api-v2-yamlstream") == 3


@pytest.mark.parametrize(
    "payload",
    [
        b"Contents: scalar\n",
        b"- Contents:\n  - scalar\n",
        b"Contents:\nnot-a-mapping-field\n",
    ],
)
def test_aws_yaml_count_rejects_unrecognized_contents_shapes(payload: bytes) -> None:
    with pytest.raises(ValueError, match="malformed yaml-stream"):
        load_adapter(REPO, "aws-cli").count_rows(payload, "s3api-v2-yamlstream")


def test_aws_large_buffered_formats_keep_counting_out_of_the_python_parser_slow_path() -> None:
    adapter = load_adapter(REPO, "aws-cli")
    json_row = (
        b'{"Key":"path/name","Size":123,"ETag":"\\"abc\\"",'
        b'"LastModified":"2026-01-01T00:00:00Z","StorageClass":"STANDARD"}'
    )
    json_payload = b'{"Contents":[' + b",".join([json_row] * 10_000) + b"]}"
    started = time.perf_counter()
    assert adapter.count_rows(json_payload, "s3api-v2-json") == 10_000
    assert time.perf_counter() - started < 1.0

    yaml_row = (
        b"  - ETag: '\"abc\"'\n"
        b"    Key: path/name\n"
        b"    LastModified: '2026-01-01T00:00:00+00:00'\n"
        b"    Size: 123\n"
        b"    StorageClass: STANDARD\n"
    )
    yaml_payload = b"- Contents:\n" + yaml_row * 10_000
    started = time.perf_counter()
    assert adapter.count_rows(yaml_payload, "s3api-v2-yamlstream") == 10_000
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    "tool", [tool for tool in PORTED if any(fixture[0] == tool for fixture in FIXTURES)]
)
def test_normalizer_can_read_an_existing_raw_path_without_stdin(tool: str, tmp_path: Path) -> None:
    """The worker path uses the same adapters without staging listing bytes."""
    mode = next(mode for fixture_tool, mode in FIXTURES if fixture_tool == tool)
    payload, prefix, _keys = FIXTURES[(tool, mode)]
    raw = tmp_path / "stdout.raw"
    raw.write_bytes(payload)
    by_stdin = run(tool, mode, prefix, payload)
    by_path = subprocess.run(
        [str(adapter_path(tool)), mode, prefix, "--input", str(raw)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    assert by_path.returncode == by_stdin.returncode, by_path.stderr
    assert by_path.stdout == by_stdin.stdout


@pytest.mark.parametrize("tool", PORTED)
def test_the_config_blob_reaches_the_normalizer(tool: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The same blob ``command.py`` compiled argv from reaches ``normalize.py`` too.

    Unused by every adapter today, but genuinely threaded through the CLI
    boundary rather than defaulted away, so a capsule whose output shape
    depends on a config key can parse its own output later.
    """
    adapter = load_adapter(REPO, tool)
    # A tool whose every mode writes a directory (disky) is handed one instead.
    stream = [mode for fixture_tool, mode in FIXTURES if fixture_tool == tool]
    mode = stream[0] if stream else next(m for t, m in sorted(DATASET_MODES) if t == tool)
    dataset = [] if stream else ["--dataset", "listing"]
    captured: list[object] = []

    def capture(*args: object, config: object = None, **_kwargs: object) -> int:
        # A dataset mode is handed its directory, then the config, positionally.
        captured.append(args[5] if config is None and len(args) > 5 else config)
        return 0

    monkeypatch.setattr(adapter, "normalize", capture)
    monkeypatch.setattr(adapter.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(b"")))
    monkeypatch.setattr(adapter.sys, "stdout", SimpleNamespace(buffer=io.BytesIO()))
    assert adapter.main([mode, "", *dataset, "--config", '{"mode": "x", "concurrency": 4}']) == 0
    assert captured == [{"mode": "x", "concurrency": 4}]


@pytest.mark.parametrize(
    ("tool", "mode"),
    sorted(set(FIXTURES) - DATASET_MODES - SINK_BOUND_MODES),
)
def test_empty_existing_raw_path_matches_empty_stdin(tool: str, mode: str, tmp_path: Path) -> None:
    """File-backed input preserves bytes-mode empty-listing/error semantics."""
    prefix = FIXTURES[(tool, mode)][1]
    raw = tmp_path / "stdout.raw"
    raw.write_bytes(b"")
    by_stdin = run(tool, mode, prefix, b"")
    by_path = subprocess.run(
        [str(adapter_path(tool)), mode, prefix, "--input", str(raw)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    assert by_path.returncode == by_stdin.returncode, by_path.stderr
    assert by_path.stdout == by_stdin.stdout
    assert by_path.stderr == by_stdin.stderr


# Modes where every physical line is a record, so a lone newline is one record
# with an empty key (s3kor) or no JSON object at all (obstore's launcher) -- a
# malformed listing the adapter refuses, not an empty one (see
# test_s3kor_refuses_lines_that_are_not_records and the obstore refusals below).
# The DataChain launcher terminates every row and writes nothing for an empty
# listing, so a lone newline is a row with no fields, not an empty listing.
LINE_IS_RECORD_MODES = {
    ("s3kor", "list"),
    ("s3kor", "list-versions"),
    ("obstore", "stream-jsonl"),
    ("datachain", "list-storage-tsv"),
    # One JSON object per physical line: the launcher writes nothing at all for
    # an empty scope, and a blank line is not a row.
    ("daft", "glob-jsonl"),
}

# Every (mode, empty payload) pair, minus the combinations that are not an
# empty listing at all — excluded from the parametrization rather than skipped
# inside it, because a skipped case reads as "not run" in exactly the place this
# file refuses to let anything read that way.
EMPTY_LISTING_CASES = [
    pytest.param(tool, mode, payload, id=f"{tool}-{mode}-{name}")
    for tool, mode in sorted(FIXTURES)
    for payload, name in ((b"", "empty"), (b"\n", "newline-only"))
    if not (payload and (tool, mode) in BINARY_MODES | LINE_IS_RECORD_MODES)
]


@pytest.mark.parametrize(("tool", "mode", "payload"), EMPTY_LISTING_CASES)
def test_an_empty_listing_normalises_to_nothing(tool: str, mode: str, payload: bytes) -> None:
    """Zero objects is a 0-row PASS, not an adapter crash.

    A `--scope prefix` verify over a prefix holding no objects, and a fan-out
    whose shards cover every key (an empty remainder), both hand the adapter an
    empty payload. The adapter must answer with exit 0 and no output, or a clean
    0-row PASS becomes an ERROR about the tool. The four s3api text modes
    regressed here once, on DuckDB's CSV sniffer reading zero columns where five
    were declared.
    """
    prefix = FIXTURES[(tool, mode)][1]
    done = run(tool, mode, prefix, payload)
    assert done.returncode == 0, done.stderr
    assert done.stdout == b""


def test_a_newline_only_parquet_stream_is_refused() -> None:
    """The other half of the newline-only rule, for the one BINARY input format.

    s3-fast-list emits parquet, so only a 0-BYTE stream is "this run listed
    nothing" — a run that listed zero objects still writes a valid 0-row parquet
    file. A lone newline is a corrupt payload, refused at exit 1 rather than
    reported as an empty listing that was never observed.
    """
    done = run("s3-fast-list", "list", "", b"\n")
    assert done.returncode == 1
    assert done.stdout == b""
    assert b"not readable parquet" in done.stderr


def test_count_rows_preserves_malformed_and_row_filter_semantics() -> None:
    import duckdb

    aws = load_adapter(REPO, "aws-cli")
    with pytest.raises(duckdb.Error, match="Expected Number of Columns: 5"):
        aws.count_rows(
            b'a/b.csv\t12\t"deadbeef"\t2026-03-16T14:41:50+00:00\n',
            "s3api-v2-text",
        )


def test_a_short_text_row_is_refused_rather_than_padded() -> None:
    """The deliberate deviation from the shell adapter — see the adapter's docstring.

    A 4-field row only comes from a TRUNCATED payload. The shell adapter printed
    ``$5`` of it as the empty string, emitting a record whose storage_class is
    neither a value nor the ``-`` that means "unexposed"; this adapter refuses
    the payload, which the verifier reports as ERROR — "no verdict was formed",
    which is the truth about a truncated listing.
    """
    payload = b'a/b.csv\t12\t"deadbeef"\t2026-03-16T14:41:50+00:00\n'
    done = run("aws-cli", "s3api-v2-text", "", payload)
    assert done.returncode != 0
    assert done.stdout == b""
    assert b"Expected Number of Columns: 5" in done.stderr


def test_aws_yaml_string_timestamp_drops_fractional_seconds() -> None:
    payload = (
        b"Contents:\n"
        b"- Key: a.txt\n"
        b"  Size: 1\n"
        b"  ETag: deadbeef\n"
        b"  LastModified: '2026-03-16T14:41:50.123456+00:00'\n"
        b"  StorageClass: STANDARD\n"
    )
    done = run("aws-cli", "s3api-v2-yamlstream", "", payload)
    assert done.returncode == 0, done.stderr
    assert done.stdout == b"a.txt\t1\tdeadbeef\t2026-03-16T14:41:50Z\tSTANDARD\n"


def test_s7cmd_aligned_reconstructs_object_and_prefix_keys_with_spaces() -> None:
    payload = (
        f"{'2026-03-16T14:41:50Z':<25}  {12:>14}    dir/object  key.txt\n"
        f"{'':25}  {'PRE':>14}    dir/common  prefix/\n"
    ).encode()
    done = run("s7cmd", "recursive-aligned", "", payload)
    assert done.returncode == 0, done.stderr
    assert [line.split(b"\t", 1)[0] for line in done.stdout.splitlines()] == [
        b"  dir/object  key.txt",
        b"  dir/common  prefix/",
    ]


S7CMD_DATE = b"2026-03-16T14:41:50Z"


@pytest.mark.parametrize(
    ("mode", "payload", "reason"),
    [
        # A row one field short: the old query emitted the ETag as the key.
        ("recursive-tsv", S7CMD_DATE + b"\t12\tSTANDARD\tetag\n", b"has 4 fields"),
        # A surplus TAB: the old query kept only the key's last fragment.
        ("recursive-tsv", S7CMD_DATE + b"\t12\tSTANDARD\tetag\tdir/a\tb\n", b"has 6 fields"),
        ("all-versions", S7CMD_DATE + b"\t12\tSTANDARD\tetag\tkey\n", b"has 5 fields"),
        ("shallow-tsv", b"\tPRE\tSTANDARD\t\tdir/\n", b"malformed PRE"),
        ("recursive-tsv", S7CMD_DATE + b"\tDELETE\t\t\tkey\n", b"malformed DELETE"),
        ("all-versions", S7CMD_DATE + b"\tDELETE\t\t\t\tkey\n", b"malformed DELETE"),
        ("recursive-tsv", b"yesterday\t12\tSTANDARD\tetag\tkey\n", b"date/size"),
        ("recursive-tsv", S7CMD_DATE + b"\t1.2KiB\tSTANDARD\tetag\tkey\n", b"date/size"),
        ("recursive-tsv", S7CMD_DATE + b"\t12\tSTANDARD\tetag\t\n", b"key is empty"),
        ("recursive-aligned", b"short row\n", b"too short"),
        (
            "recursive-aligned",
            f"{'2026-03-16T14:41:50Z':<25}  {123456789012345:>14} key\n".encode(),
            b"overflowing",
        ),
        (
            "recursive-aligned",
            f"{'not-a-date':<25}  {12:>14}  key\n".encode(),
            b"date/size",
        ),
    ],
)
def test_s7cmd_text_modes_refuse_malformed_framing_in_both_paths(
    mode: str, payload: bytes, reason: bytes
) -> None:
    done = run("s7cmd", mode, "", payload)
    assert done.returncode != 0
    assert reason in done.stderr
    adapter = load_adapter(REPO, "s7cmd")
    with pytest.raises(ContractViolation, match=reason.decode()):
        adapter.count_rows(payload, mode)


@pytest.mark.parametrize(
    ("mode", "payload"),
    [
        ("recursive-tsv", S7CMD_DATE + b"\t1\tSTANDARD\tetag\tliteral\\x0akey\n"),
        ("all-versions", S7CMD_DATE + b"\t1\tSTANDARD\tetag\tnull\tliteral\\x7fkey\n"),
        ("shallow-tsv", b"\tPRE\t\t\tdir\\x09/\n"),
        ("recursive-aligned", f"{'2026-03-16T14:41:50Z':<25}  {1:>14}  a\\x1bb\n".encode()),
        ("recursive-one", b"a\\x00b\n"),
        ("recursive-one-nosort", b"a\\x0db\n"),
    ],
)
def test_s7cmd_text_modes_refuse_its_ambiguous_control_escape(mode: str, payload: bytes) -> None:
    # s7cmd writes a control character as \xNN with lowercase hex, so a key whose
    # text output holds that sequence may be the escape or the literal text.
    done = run("s7cmd", mode, "", payload)
    assert done.returncode != 0
    assert b"ambiguous" in done.stderr
    adapter = load_adapter(REPO, "s7cmd")
    with pytest.raises(ContractViolation, match="ambiguous"):
        adapter.count_rows(payload, mode)


@pytest.mark.parametrize(
    ("mode", "payload"),
    [
        # A correctly padded aligned row whose key holds a raw TAB.
        ("recursive-aligned", f"{'2026-03-16T14:41:50Z':<25}  {12:>14}  a\tb\n".encode()),
        # A five-field TSV row ending in CR LF: the CR stays in the key.
        ("recursive-tsv", S7CMD_DATE + b"\t1\tSTANDARD\tetag\tkey\r\n"),
        ("recursive-one", b"key\r\n"),
        # An empty ETag or storage class passes framing but not contract v2.
        ("recursive-tsv", S7CMD_DATE + b"\t1\tSTANDARD\t\tkey\n"),
        ("recursive-tsv", S7CMD_DATE + b"\t1\t\tetag\tkey\n"),
        # A year contract v2 cannot spell.
        ("recursive-tsv", b"+12026-03-16T14:41:50Z\t1\tSTANDARD\tetag\tkey\n"),
    ],
)
def test_s7cmd_count_and_normalize_refuse_the_same_contract_violations(
    mode: str, payload: bytes
) -> None:
    # Counting used to accept these while normalizing refused them; both paths
    # now consume one record parser, so both refuse.
    done = run("s7cmd", mode, "", payload)
    assert done.returncode != 0
    assert done.stdout == b""
    with pytest.raises(ContractViolation):
        load_adapter(REPO, "s7cmd").count_rows(payload, mode)


def _s7cmd_aligned(date: str, size: str, key: bytes) -> bytes:
    return f"{date:<25}  {size:>14}  ".encode() + key


# Every line here is fed to EVERY s7cmd mode, alone and after a line that mode
# accepts, so a line valid in one mode is a refusal class in the others.
S7CMD_PROPERTY_LINES: dict[str, bytes] = {
    "tsv5": S7CMD_DATE + b"\t1\tSTANDARD\tetag\tkey",
    "tsv5-dash-etag": S7CMD_DATE + b"\t1\tSTANDARD\t-\tkey",
    "tsv5-dash-class": S7CMD_DATE + b"\t1\t-\tetag\tkey",
    "tsv5-dash-size": S7CMD_DATE + b"\t-\tSTANDARD\tetag\tkey",
    "tsv5-pre": b"\tPRE\t\t\tdir/",
    "tsv6": S7CMD_DATE + b"\t1\tSTANDARD\tetag\tv1\tkey",
    "tsv6-pre": b"\tPRE\t\t\t\tdir/",
    "tsv6-delete": S7CMD_DATE + b"\tDELETE\t\t\tv2\tkey",
    "tsv6-bad-version": S7CMD_DATE + b"\t1\tSTANDARD\tetag\tv\xff\tkey",
    "tsv6-delete-bad-version": S7CMD_DATE + b"\tDELETE\t\t\tv\xff\tkey",
    "tsv4": S7CMD_DATE + b"\t1\tSTANDARD\tetag",
    "tsv-surplus-tab": S7CMD_DATE + b"\t1\tSTANDARD\tetag\tdir/a\tb\tc",
    "tsv-empty-key": S7CMD_DATE + b"\t1\tSTANDARD\tetag\t",
    "tsv-cr": S7CMD_DATE + b"\t1\tSTANDARD\tetag\tkey\r",
    "tsv-escape": S7CMD_DATE + b"\t1\tSTANDARD\tetag\ta\\x0ab",
    "tsv-bad-utf8-key": S7CMD_DATE + b"\t1\tSTANDARD\tetag\tk\xff",
    "tsv-empty-etag": S7CMD_DATE + b"\t1\tSTANDARD\t\tkey",
    "tsv-empty-class": S7CMD_DATE + b"\t1\t\tetag\tkey",
    "tsv-space-class": S7CMD_DATE + b"\t1\tSTANDARD IA\tetag\tkey",
    "tsv-long-year": b"+12026-03-16T14:41:50Z\t1\tSTANDARD\tetag\tkey",
    "aligned": _s7cmd_aligned("2026-03-16T14:41:50Z", "12", b"  dir/a key"),
    "aligned-pre": _s7cmd_aligned("", "PRE", b"dir/"),
    "aligned-tab": _s7cmd_aligned("2026-03-16T14:41:50Z", "12", b"a\tb"),
    "aligned-cr": _s7cmd_aligned("2026-03-16T14:41:50Z", "12", b"key\r"),
    "aligned-overflow": f"{'2026-03-16T14:41:50Z':<25}  {123456789012345:>14} key".encode(),
    "aligned-short": b"short row",
    "one": b"dir/key",
    "one-escape": b"a\\x7fb",
    "one-bad-utf8": b"\xff",
    "one-dash": b"-",
    "json": b'{"ETag":"\\"e\\"","Key":"a","LastModified":"2026-03-16T14:41:50Z","Size":1,'
    b'"StorageClass":"STANDARD"}',
    "json-prefix": b'{"Prefix":"dir/"}',
    "json-dash-mtime": b'{"Key":"a","LastModified":"-"}',
    "json-dash-etag": b'{"Key":"a","ETag":"-","Size":1}',
    "json-bad-mtime": b'{"Key":"a","LastModified":"yesterday"}',
    "json-tab-key": b'{"Key":"a\\tb"}',
    "json-no-key": b'{"Size":1}',
    "json-negative-size": b'{"Key":"a","Size":-1}',
    "json-space-class": b'{"Key":"a","StorageClass":"A B"}',
    "json-broken": b"{",
}

S7CMD_VALID_LINE = {
    "recursive-tsv": "tsv5",
    "recursive-tsv-nosort": "tsv5",
    "max-depth": "tsv5-pre",
    "shallow-tsv": "tsv5-pre",
    "all-versions": "tsv6",
    "recursive-aligned": "aligned",
    "recursive-one": "one",
    "recursive-one-nosort": "one",
    "recursive-json": "json",
}


def _s7cmd_outcome(func: Callable[..., object], *args: object) -> tuple[bool, object]:
    """Run one adapter path; any exception is that path's refusal."""
    try:
        return True, func(*args)
    except Exception as exc:
        return False, type(exc).__name__


@pytest.mark.parametrize("mode", sorted(S7CMD_VALID_LINE))
def test_s7cmd_count_and_normalize_accept_and_refuse_identically(mode: str) -> None:
    """Property: for every generated payload, count_rows and normalize agree.

    Both accept it, with the count equal to the emitted records, or both refuse
    it; and a refused normalization writes nothing.
    """
    adapter = load_adapter(REPO, "s7cmd")
    valid = S7CMD_PROPERTY_LINES[S7CMD_VALID_LINE[mode]]
    payloads = [b"", b"\n", valid + b"\n"]
    for line in S7CMD_PROPERTY_LINES.values():
        payloads += [line + b"\n", line, valid + b"\n" + line + b"\n", line + b"\n" + valid + b"\n"]
    accepted = refused = 0
    for payload in payloads:
        counted_ok, counted = _s7cmd_outcome(adapter.count_rows, payload, mode)
        out = io.BytesIO()
        normalized_ok, _ = _s7cmd_outcome(adapter.normalize, out, payload, mode)
        assert counted_ok == normalized_ok, (mode, payload, counted)
        if counted_ok:
            accepted += 1
            assert counted == len(out.getvalue().splitlines()), (mode, payload)
        else:
            refused += 1
            assert out.getvalue() == b"", (mode, payload)
    assert accepted and refused


@pytest.mark.parametrize("fixture", ["tsv6-bad-version", "tsv6-delete-bad-version"])
def test_s7cmd_all_versions_refuses_an_invalid_version_id_in_both_paths(fixture: str) -> None:
    # Agreement alone would pass if both paths wrongly accepted; pin the refusal.
    adapter = load_adapter(REPO, "s7cmd")
    payload = S7CMD_PROPERTY_LINES[fixture] + b"\n"
    with pytest.raises(ContractViolation, match="UTF-8"):
        adapter.count_rows(payload, "all-versions")
    out = io.BytesIO()
    with pytest.raises(ContractViolation, match="UTF-8"):
        adapter.normalize(out, payload, "all-versions")
    assert out.getvalue() == b""


def test_s7cmd_json_dash_sentinel_is_accepted_as_unexposed_in_both_paths() -> None:
    adapter = load_adapter(REPO, "s7cmd")
    payload = S7CMD_PROPERTY_LINES["json-dash-mtime"] + b"\n"
    assert adapter.count_rows(payload, "recursive-json") == 1
    out = io.BytesIO()
    assert adapter.normalize(out, payload, "recursive-json") == 0
    assert out.getvalue() == b"a\t-\t-\t-\t-\n"


def test_s7cmd_json_count_matches_normalization_and_refuses_what_it_refuses() -> None:
    adapter = load_adapter(REPO, "s7cmd")
    good = (
        b'{"ETag":"\\"8f60\\"","Key":"a","LastModified":"2026-03-16T14:41:50Z","Size":1,'
        b'"StorageClass":"STANDARD"}\n{"Prefix":"dir/"}\n'
    )
    assert adapter.count_rows(good, "recursive-json") == 2
    bad = b'{"Prefix":"dir\\tx/"}\n'
    assert run("s7cmd", "recursive-json", "", bad).returncode != 0
    with pytest.raises(ContractViolation):
        adapter.count_rows(bad, "recursive-json")


@pytest.mark.parametrize("key", [b"upper\\x0Akey", b"printable\\x41key", b"back\\slash"])
def test_s7cmd_keeps_backslash_text_its_escaper_never_produces(key: bytes) -> None:
    payload = S7CMD_DATE + b"\t1\tSTANDARD\tetag\t" + key + b"\n"
    done = run("s7cmd", "recursive-tsv", "", payload)
    assert done.returncode == 0, done.stderr
    assert done.stdout.split(b"\t", 1)[0] == key
    assert load_adapter(REPO, "s7cmd").count_rows(payload, "recursive-tsv") == 1


def test_s7cmd_all_versions_accepts_object_prefix_and_delete_marker_rows() -> None:
    payload = (
        S7CMD_DATE + b"\t1\tSTANDARD\tetag\tv1\ta\n"
        b"\tPRE\t\t\t\tdir/\n" + S7CMD_DATE + b"\tDELETE\t\t\tv2\tb\n"
    )
    done = run("s7cmd", "all-versions", "", payload)
    assert done.returncode == 0, done.stderr
    assert [line.split(b"\t", 1)[0] for line in done.stdout.splitlines()] == [b"a", b"dir/", b"b"]
    assert load_adapter(REPO, "s7cmd").count_rows(payload, "all-versions") == 3


def test_s7cmd_aligned_refuses_a_tab_in_a_key_instead_of_rewriting_it() -> None:
    payload = f"{'2026-03-16T14:41:50Z':<25}  {12:>14}  \tdir/object.txt\n".encode()
    done = run("s7cmd", "recursive-aligned", "", payload)
    assert done.returncode != 0
    assert b"cannot carry" in done.stderr


class OneBatch:
    """A ResultSet stand-in: one batch of rows, then exhaustion."""

    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self.batches = [rows]

    def fetchmany(self, size: int = 0) -> list[tuple[object, ...]]:
        return self.batches.pop() if self.batches else []


def test_a_non_varchar_column_is_a_contract_violation_not_a_type_error() -> None:
    """`tools/**` is outside mypy, so a query that lost its CAST fails only at runtime.

    It has to fail as a ``ContractViolation`` — the emit boundary's own error
    class, which the verifier reads as an adapter-contract violation — and not as
    a ``TypeError`` raised out of a regex several frames deeper.
    """
    out = io.BytesIO()
    with pytest.raises(ContractViolation):
        emit_result(out, OneBatch([("a/b.csv", 12, None, "2026-03-16T14:41:50Z", None)]))
    assert out.getvalue() == b""


def test_row_order_survives_a_payload_big_enough_to_parallelise() -> None:
    """Row order IS the adapter's output, and the verifier compares bytes.

    ``duckdb_adapter.connect`` pins ``preserve_insertion_order``; without an
    assertion over a payload large enough for DuckDB to split across threads,
    nothing offline would notice it being unset or its default changing. The
    threshold is real: with the setting off, this reader returns these rows in
    file order below ~20 MB and out of it above, so a payload smaller than this
    one would pass either way. The keys descend, so a re-ordering scan cannot
    accidentally reproduce them.
    """
    rows = 400_000
    keys = [f"k/{index:06d}.csv" for index in reversed(range(rows))]
    payload = b"".join(
        f'{key}\t{i}\t"deadbeef"\t2026-03-16T14:41:50+00:00\tSTANDARD\n'.encode()
        for i, key in enumerate(keys)
    )
    done = run("aws-cli", "s3api-v2-text", "", payload)
    assert done.returncode == 0, done.stderr
    emitted = [line.split(b"\t", 1)[0] for line in done.stdout.splitlines()]
    assert emitted == [key.encode() for key in keys]


@pytest.mark.parametrize("tool", PORTED)
def test_unknown_mode_is_refused(tool: str) -> None:
    done = run(tool, "no-such-mode", "", b"")
    assert done.returncode != 0
    assert done.stdout == b""
    assert b"unknown mode" in done.stderr


def test_rclone_refuses_a_key_the_framing_cannot_carry() -> None:
    """The fidelity bug the shell adapter documented, made structural.

    ``jq -r … @tsv`` C-escaped a TAB in a key and emitted a record whose key was
    not the key the bucket holds. Reading the JSON with DuckDB and handing the
    key to the contract's own validation cannot do that: the record is refused
    instead.
    """
    payload = (
        b'[\n{"Path":"a\\tb.csv","Size":1,'
        b'"ModTime":"2026-03-16T15:01:21.000000000Z","IsDir":false,"Tier":"STANDARD"}\n]\n'
    )
    done = run("rclone", "recursive-fastlist", "", payload)
    assert done.returncode != 0
    assert b"ContractViolation" in done.stderr
    assert done.stdout == b""


@pytest.mark.parametrize("tool", PORTED)
def test_the_committed_payload_corpus_is_the_pinned_one(tool: str) -> None:
    """Discovery alone cannot police the denominator — see ``EXPECTED_PAYLOADS``."""
    assert corpus_shortfall(REPO, tool) == ""


@pytest.mark.parametrize(
    ("mode", "probe"),
    [
        ("list", S3KOR_LIST_PROBE),
        ("list-versions", "tools/s3kor/receipts/smoke/_capability/list-versions/stderr.txt"),
    ],
)
def test_s3kor_refuses_the_committed_panic_probes(mode: str, probe: str) -> None:
    """The payloads the adapter refuses rather than normalises.

    s3kor's only committed receipts are v0.0.37 capability probes that panicked, so
    the stream the corpus selects is a Go stack trace. Every line is read as a
    record, and both modes refuse the trace at its blank second line, an empty
    record, before reaching its TAB-indented frames (which the five-column framing
    could not carry either). Both counting and normalization refuse it; `verify`
    records a normalize error as a gap and reports the group INCOMPLETE rather than
    comparing a stack trace as a listing. In-repo bytes, so this holds with no data
    directory.
    """
    payload = (REPO / probe).read_bytes()
    done = run("s3kor", mode, "", payload)
    assert done.returncode == 1
    assert done.stdout == b""
    assert b"ContractViolation" in done.stderr
    assert b"line 2" in done.stderr
    with pytest.raises(ContractViolation, match="line 2"):
        load_adapter(REPO, "s3kor").count_rows(payload, mode)


@pytest.mark.parametrize(
    ("mode", "payload", "keys"),
    [
        (
            "list",
            b"Using custom endpoint [literal-key] on region [still-a-key]\nz\n",
            [b"Using custom endpoint [literal-key] on region [still-a-key]", b"z"],
        ),
        (
            "list-versions",
            b"null Using custom endpoint [literal-key] on region [still-a-key]\nnull z\n",
            [b"Using custom endpoint [literal-key] on region [still-a-key]", b"z"],
        ),
        ("list", b"unterminated", [b"unterminated"]),
        ("list", b" \n   \n", [b" ", b"   "]),
        ("list-versions", b"null  \nv2    \n", [b" ", b"   "]),
        (
            "list-versions",
            b"v1 a key with spaces\nv2 a key with spaces\n",
            [b"a key with spaces"] * 2,
        ),
    ],
)
def test_s3kor_keeps_every_line_as_a_key(mode: str, payload: bytes, keys: list[bytes]) -> None:
    """v0.2.2 prints nothing but records on stdout, so no line is filtered.

    v0.0.37 printed a custom-endpoint notice on stdout ahead of the keys and its
    adapter dropped a first line of that shape; at v0.2.2 the notice is on stderr,
    so a first key spelled like it is a key and must survive.
    """
    done = run("s3kor", mode, "", payload)
    assert done.returncode == 0, done.stderr
    assert [record.key for record in read_records(io.BytesIO(done.stdout))] == keys
    assert load_adapter(REPO, "s3kor").count_rows(payload, mode) == len(keys)


@pytest.mark.parametrize(
    ("mode", "payload"),
    [
        ("list", b"\n"),
        ("list", b"a\n\nb\n"),
        ("list", b"a\tb\n"),
        ("list-versions", b"\n"),
        ("list-versions", b"null a\nnospace\n"),
        ("list-versions", b" a\n"),
        ("list-versions", b"null \n"),
        ("list-versions", b"null a\tb\n"),
    ],
)
def test_s3kor_refuses_lines_that_are_not_records(mode: str, payload: bytes) -> None:
    """Counting and normalization refuse the same malformed lines.

    v0.2.2 prints keys and version ids through ``aws.ToString``, so a field the SDK
    left unset prints as an empty string where v0.0.37 would have panicked: an
    empty line, or a version line with an empty id or key. None of those is an
    object, and skipping them would hide a malformed response.
    """
    done = run("s3kor", mode, "", payload)
    assert done.returncode == 1
    assert done.stdout == b""
    assert b"ContractViolation" in done.stderr
    with pytest.raises(ContractViolation):
        load_adapter(REPO, "s3kor").count_rows(payload, mode)


@pytest.mark.parametrize("tool", PORTED)
def test_the_modes_no_committed_payload_reaches_are_the_known_ones(tool: str) -> None:
    """Pins today's coverage, per tool — see ``UNEXERCISED``.

    Some declared modes have no replayable committed payload. The synthetic
    fixture matrix still checks their adapter behavior, while the pinned corpus
    gate explicitly records that historical payload coverage says nothing about
    them. If this fails, either coverage arrived or the corpus stopped reaching
    a mode it used to.
    """
    assert unexercised_modes(REPO, tool) == UNEXERCISED.get(tool, set())


# ── swath: the v0.6.0 capsule, against its real observed output ──────────


def _swath_sink(tmp_path: Path, mode: str) -> Path:
    """A writable copy of one observed mode's sink (``native/``)."""
    native = tmp_path / "native"
    shutil.copytree(SWATH_OBSERVED / mode / "native", native)
    return native


def _swath_dataset(native: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    """Normalize the sink's dataset the way the verifier does: by its directory."""
    listing = native if native.name == "listing" else native / "listing"
    return subprocess.run(
        [str(adapter_path("swath")), "list-dataset", "", *args, "--dataset", str(listing)],
        capture_output=True,
        check=False,
    )


def _rewrite_json(path: Path, change: object) -> None:
    document = json.loads(path.read_text())
    change(document)  # type: ignore[operator]
    path.write_text(json.dumps(document))


def test_swath_dataset_round_trips_the_observed_listing(tmp_path: Path) -> None:
    """The real dataset normalizes to the populated keys from its directory, and
    the worker counts the same rows from the sink's declared ``listing``."""
    native = _swath_sink(tmp_path, "list-dataset")
    done = _swath_dataset(native)
    assert done.returncode == 0, done.stderr
    records = list(read_records(io.BytesIO(done.stdout)))
    assert [record.key for record in records] == SWATH_KEYS
    assert done.stdout == (SWATH_OBSERVED / "normalized.txt").read_bytes()
    adapter = load_adapter(REPO, "swath")
    assert adapter.count_rows(b"", "list-dataset", native_root=str(native)) == len(SWATH_KEYS)


def test_swath_dataset_reads_only_the_parts_its_manifest_names(tmp_path: Path) -> None:
    """A part on disk the manifest does not name is read by neither entry point."""
    native = _swath_sink(tmp_path, "list-dataset")
    data = native / "listing" / "data"
    shutil.copy(data / "part-00000.parquet", data / "part-00001.parquet")
    done = _swath_dataset(native)
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == len(SWATH_KEYS)
    adapter = load_adapter(REPO, "swath")
    assert adapter.count_rows(b"", "list-dataset", native_root=str(native)) == len(SWATH_KEYS)


@pytest.mark.parametrize(
    ("damage", "reason"),
    [
        ("missing", "part named by the manifest is missing: data/part-00000.parquet"),
        ("truncated", "part data/part-00000.parquet is 100 bytes; the manifest records"),
    ],
)
def test_swath_dataset_refuses_a_missing_or_truncated_named_part(
    tmp_path: Path, damage: str, reason: str
) -> None:
    native = _swath_sink(tmp_path, "list-dataset")
    part = native / "listing/data/part-00000.parquet"
    if damage == "missing":
        part.unlink()
    else:
        part.write_bytes(part.read_bytes()[:100])
    assert _swath_agree("list-dataset", native, reason=reason) == "refuse"


def _no_manifest(native: Path) -> None:
    (native / "listing" / "manifest.json").unlink()


def _current_pointer(native: Path) -> None:
    (native / "listing" / "CURRENT").write_text("0" * 64 + "\n")


def _patches(native: Path) -> None:
    (native / "listing" / "patches").mkdir()


def _error_json(native: Path) -> None:
    (native / "listing" / "error.json").write_text("{}")


def _manifest(native: Path, change: object) -> None:
    _rewrite_json(native / "listing" / "manifest.json", change)


def _report(native: Path, change: object) -> None:
    """Change the run report, and the dataset's ``run.json`` copy of it, alike."""
    _rewrite_json(native / "swath-report.json", change)
    if (native / "listing" / "run.json").exists():
        _rewrite_json(native / "listing" / "run.json", change)


def _coverage(name: str, value: object) -> object:
    return lambda m: m["extensions"]["swath"]["coverage"].__setitem__(name, value)


def _part(name: str, value: object) -> object:
    return lambda m: m["parts"][0].__setitem__(name, value)


def _part_rows_one(native: Path) -> None:
    """Manifest and report agree on 1 row; the part's footer holds the real count."""
    _manifest(native, _part("rows", 1))
    for name in ("rows_fetched", "rows_emitted", "rows_durable"):
        _report(native, _set(f"output.{name}", 1))
    _report(native, lambda r: r["output"].__setitem__("rows_committed", 1))


SWATH_DATASET_REFUSALS = {
    # A run that dies before commit leaves parts and no manifest: no dataset.
    "no-manifest": (_no_manifest, b"manifest is missing"),
    "current-pointer": (_current_pointer, b"dataset has CURRENT"),
    "patches": (_patches, b"dataset has patches"),
    "error-json": (_error_json, b"dataset has error.json"),
    "draft-revision-2": (
        lambda n: _manifest(n, lambda m: m.__setitem__("draft_revision", 2)),
        b"is not SeekParquet format 0 draft revision 1",
    ),
    "versions-schema": (
        lambda n: _manifest(n, lambda m: m.__setitem__("schema_id", "swath/s3-versions/v1")),
        b"manifest schema_id is 'swath/s3-versions/v1'",
    ),
    "extension-version-2": (
        lambda n: _manifest(n, lambda m: m["extensions"]["swath"].__setitem__("version", 2)),
        b"swath extension version is 2",
    ),
    "refresh-lineage": (
        lambda n: _manifest(
            n,
            lambda m: m["extensions"]["swath"].__setitem__("initial_manifest_sha256", "0" * 64),
        ),
        b"manifest carries refresh lineage",
    ),
    "incomplete": (
        lambda n: _manifest(n, _coverage("complete", False)),
        b"coverage is not complete",
    ),
    "stopped-early": (
        lambda n: _manifest(n, _coverage("stop_reason", "max_keys")),
        b"coverage stop_reason is 'max_keys'",
    ),
    "filtered": (
        lambda n: _manifest(n, _coverage("filters", [{"filter": "include", "value": "a"}])),
        b"listing was filtered",
    ),
    "sliced-part": (
        lambda n: _manifest(n, _part("first_row", 0)),
        b"(a slice, or not a fresh draft-1 entry)",
    ),
    "escaping-part": (
        lambda n: _manifest(n, _part("path", "../listing/data/part-00000.parquet")),
        b"not the fresh writer's",
    ),
    "part-size": (
        lambda n: _manifest(n, _part("bytes", 1)),
        f"is {SWATH_PART_BYTES} bytes; the manifest records 1".encode(),
    ),
    "part-digest": (
        lambda n: _manifest(n, _part("sha256", "0" * 64)),
        b"does not hash to the manifest's sha256",
    ),
    "part-rows": (
        lambda n: _part_rows_one(n),
        b"part data/part-00000.parquet holds 318 rows; the manifest records 1",
    ),
    "no-report": (lambda n: (n / "swath-report.json").unlink(), b"run report is missing"),
    "report-rows": (
        lambda n: _report(n, lambda r: r["output"].__setitem__("rows_committed", 1)),
        b"output.rows_committed is 1; the product holds 318",
    ),
    "report-stopped": (
        lambda n: _report(n, lambda r: r["outcome"].__setitem__("status", "stopped")),
        b"status 'stopped'",
    ),
    "report-resumed": (
        lambda n: _report(n, lambda r: r["output"].__setitem__("rows_retained", 5)),
        b"'rows_retained': 5",
    ),
}


@pytest.mark.parametrize("case", sorted(SWATH_DATASET_REFUSALS))
def test_swath_refuses_a_dataset_that_is_not_one_fresh_complete_listing(
    tmp_path: Path, case: str
) -> None:
    """Refuse loudly, before any row: never a partial listing as success."""
    damage, message = SWATH_DATASET_REFUSALS[case]
    native = _swath_sink(tmp_path, "list-dataset")
    damage(native)
    done = _swath_dataset(native)
    assert done.returncode == 1
    assert done.stdout == b""
    assert message in done.stderr
    adapter = load_adapter(REPO, "swath")
    if case in SWATH_VERIFIER_ONLY:
        assert adapter.count_rows(b"", "list-dataset", native_root=str(native)) == len(SWATH_KEYS)
        return
    with pytest.raises(Exception, match=r"\w"):
        adapter.count_rows(b"", "list-dataset", native_root=str(native))


@pytest.mark.parametrize(
    ("mode", "product"),
    [("list-tsv", "listing.tsv"), ("list-tsv-zst", "listing.tsv.zst")],
)
def test_swath_text_count_requires_the_run_report_to_agree(
    tmp_path: Path, mode: str, product: str
) -> None:
    """Exit 0 and a well-formed stream are not enough: the worker's count also
    needs Swath's own report to say the listing completed with these rows."""
    adapter = load_adapter(REPO, "swath")
    native = _swath_sink(tmp_path, mode)
    data = (native / product).read_bytes()
    assert adapter.count_rows(data, mode, native_root=str(native)) == len(SWATH_KEYS)

    report = native / "swath-report.json"
    original = report.read_text()
    _report(native, lambda r: r["output"]["text"].__setitem__("rows", 1))
    with pytest.raises(Exception, match=r"output\.text\.rows is 1"):
        adapter.count_rows(data, mode, native_root=str(native))

    # The real report of a stream whose reader closed early: exit 0, stopped.
    shutil.copy(SWATH_OBSERVED / "closed-early/native/swath-report.json", report)
    if mode == "list-tsv":
        with pytest.raises(Exception, match=r"status 'stopped'.*downstream_closed"):
            adapter.count_rows(data, mode, native_root=str(native))

    report.write_text(original)
    _report(native, lambda r: r["outcome"].__setitem__("complete", False))
    with pytest.raises(Exception, match="complete False"):
        adapter.count_rows(data, mode, native_root=str(native))

    report.unlink()
    with pytest.raises(Exception, match="run report is missing"):
        adapter.count_rows(data, mode, native_root=str(native))


def test_swath_text_count_refuses_a_report_for_the_other_text_mode(tmp_path: Path) -> None:
    adapter = load_adapter(REPO, "swath")
    native = _swath_sink(tmp_path, "list-tsv")
    shutil.copy(SWATH_OBSERVED / "list-tsv-zst/native/swath-report.json", native)
    data = (native / "listing.tsv").read_bytes()
    with pytest.raises(Exception, match="not tsv/none"):
        adapter.count_rows(data, "list-tsv", native_root=str(native))


HEADER = (
    b"key\tsize\tlast_modified\tetag\tstorage_class\towner_id\towner_display_name"
    b"\tchecksum_algorithm\tchecksum_type\n"
)


def _row(
    key: bytes, *, mtime: bytes = b"2026-03-16T14:41:50.999999Z", sc: bytes = b"STANDARD"
) -> bytes:
    return key + b"\t1\t" + mtime + b"\tabc-2\t" + sc + b"\t\\N\t\\N\t\\N\t\\N\n"


def test_swath_tsv_unescapes_keys_truncates_fractions_and_keeps_nulls() -> None:
    payload = (
        HEADER
        + _row(b"\\\\N")
        + _row(b"a\\\\b")
        + _row(b"c\\x01d")
        + _row(b"no-class", sc=b"\\N")
        + _row(b"no-time", mtime=b"\\N")
    )
    done = run("swath", "list-tsv", "", payload)
    assert done.returncode == 0, done.stderr
    records = list(read_records(io.BytesIO(done.stdout)))
    assert [record.key for record in records] == [
        b"\\N",
        b"a\\b",
        b"c\x01d",
        b"no-class",
        b"no-time",
    ]
    assert records[1].mtime == "2026-03-16T14:41:50Z"
    assert records[1].etag == "abc-2"
    assert records[3].storage_class is None
    assert records[4].mtime is None


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (HEADER + _row(b"tab\\tkey"), b"ContractViolation"),
        (HEADER + _row(b"bad\\qescape"), b"unknown escape"),
        (HEADER + _row(b"upper\\xFFhex"), b"unknown escape"),
        (HEADER + _row(b"dangling\\"), b"dangling backslash"),
        (HEADER + b"short\t1\n", b"fields where the header names 9"),
        (_row(b"no-header"), b"header"),
        (HEADER.replace(b"\tchecksum_type", b"\tversion_id") + _row(b"v"), b"version columns"),
        (HEADER + _row(b"k", mtime=b"2026-03-16 14:41:50"), b"not a Swath UTC time"),
        (HEADER + _row(b"a") + b"\n" + _row(b"b"), b"blank line"),
    ],
)
def test_swath_tsv_refuses_what_swath_does_not_write(payload: bytes, message: bytes) -> None:
    done = run("swath", "list-tsv", "", payload)
    assert done.returncode == 1
    assert message in done.stderr


def test_swath_header_only_tsv_is_an_empty_listing() -> None:
    done = run("swath", "list-tsv", "", HEADER)
    assert done.returncode == 0, done.stderr
    assert done.stdout == b""
    assert load_adapter(REPO, "swath").count_rows(HEADER, "list-tsv") == 0


def test_swath_zst_refuses_a_stream_that_is_not_zstandard() -> None:
    done = run("swath", "list-tsv-zst", "", HEADER)
    assert done.returncode == 1
    assert b"not a Zstandard frame" in done.stderr


# ── swath: counting and normalizing, on every payload ───────────────────────
#
# One table per product kind. Every payload below — the observed products,
# each class of damage to their bytes, each mutation of the run report and the
# manifest — goes through BOTH the worker's ``count_rows`` (handed the sink, as
# ``measure.py`` hands it) and ``normalize.py`` (handed the product the way the
# verifier hands a published sink). For the text modes the two must accept or
# refuse together, with the same row count when they accept. For a dataset they
# must too, except for the defects only row-level validation can see
# (``SWATH_VERIFIER_ONLY``): there the count accepts with a stated row count and
# ``normalize`` refuses. Content damage is applied with the report's byte count
# corrected, so it is the content check, not the report, that has to catch it.

SWATH_TEXT_PRODUCTS = {"list-tsv": "listing.tsv", "list-tsv-zst": "listing.tsv.zst"}


def _swath_plain(native: Path, mode: str) -> bytes:
    import zstandard

    raw = (native / SWATH_TEXT_PRODUCTS[mode]).read_bytes()
    if mode == "list-tsv-zst":
        return zstandard.ZstdDecompressor().decompress(raw)
    return raw


def _swath_store(native: Path, mode: str, plain: bytes, *, checksum: bool = True) -> None:
    """Write ``plain`` as the mode's product and correct the report's byte count."""
    import zstandard

    product = plain
    if mode == "list-tsv-zst":
        product = zstandard.ZstdCompressor(write_checksum=checksum).compress(plain)
    _swath_set_product(native, mode, product)


def _swath_set_product(native: Path, mode: str, product: bytes) -> None:
    (native / SWATH_TEXT_PRODUCTS[mode]).write_bytes(product)
    _report(native, lambda r: r["output"]["text"].__setitem__("bytes", len(product)))


def _content(change: Any) -> Any:
    def apply(native: Path, mode: str) -> None:
        _swath_store(native, mode, change(_swath_plain(native, mode)))

    return apply


def _raw(change: Any, *, correct_bytes: bool) -> Any:
    def apply(native: Path, mode: str) -> None:
        product = change((native / SWATH_TEXT_PRODUCTS[mode]).read_bytes())
        if correct_bytes:
            _swath_set_product(native, mode, product)
        else:
            (native / SWATH_TEXT_PRODUCTS[mode]).write_bytes(product)

    return apply


def _text_report(change: Any) -> Any:
    return lambda native, mode: _report(native, change)


def _set(path: str, value: object) -> Any:
    *parents, leaf = path.split(".")

    def change(document: dict[str, Any]) -> None:
        for name in parents:
            document = document[name]
        document[leaf] = value

    return change


def _argv_plus(token: str) -> Any:
    return lambda r: r["invocation"]["argv"].insert(1, token)


def _drop_last_row(native: Path, mode: str) -> None:
    """One row short, with only the report's text counters made to match."""
    plain = _swath_plain(native, mode)
    _swath_store(native, mode, plain[: plain[:-1].rfind(b"\n") + 1])
    _report(native, lambda r: r["output"]["text"].__setitem__("rows", len(SWATH_KEYS) - 1))


def _zst_frames(native: Path, mode: str, *, content_size: bool) -> None:
    """The same rows as two checksummed frames, as a multi-job compressor can write."""
    import zstandard

    plain = _swath_plain(native, mode)
    cut = plain.find(b"\n", len(plain) // 2) + 1
    compressor = zstandard.ZstdCompressor(write_checksum=True, write_content_size=content_size)
    _swath_set_product(
        native, mode, compressor.compress(plain[:cut]) + compressor.compress(plain[cut:])
    )


SWATH_ZST_VALID = {
    "zst-two-frames": lambda native, mode: _zst_frames(native, mode, content_size=True),
    "zst-two-frames-without-content-size": lambda native, mode: _zst_frames(
        native, mode, content_size=False
    ),
}

LONG_KEY = b"data/" + b"k" * 1100

SWATH_TEXT_PAYLOADS: dict[str, Any] = {
    "valid": lambda native, mode: None,
    # Content: decoding, escapes, framing, timestamps, ASCII fields, key limits.
    "escaped-tab-in-key": _content(lambda p: p.replace(b"ctrl\\x01byte", b"ctrl\\tbyte")),
    "malformed-hex": _content(lambda p: p.replace(b"ctrl\\x01byte", b"ctrl\\xZZbyte")),
    "uppercase-hex": _content(lambda p: p.replace(b"del\\x7fbyte", b"del\\x7Fbyte")),
    "dangling-backslash": _content(lambda p: p.replace(b"del\\x7fbyte\t", b"del\\\t")),
    "null-key": _content(lambda p: p.replace(b"  leading and trailing  \t", b"\\N\t", 1)),
    "bad-timestamp": _content(lambda p: re.sub(rb"T(\d\d):", rb" \1:", p, count=1)),
    "non-ascii-storage-class": _content(
        lambda p: p.replace(b"\tSTANDARD\t", b"\tSTAND\xc3\xa9RD\t", 1)
    ),
    "extra-field": _content(lambda p: p.replace(b"FULL_OBJECT\n", b"FULL_OBJECT\tX\n", 1)),
    "blank-line": _content(lambda p: p.replace(b"checksum_type\n", b"checksum_type\n\n", 1)),
    "key-over-1024-bytes": _content(
        lambda p: p.replace(b"data/d00/f000.bin", LONG_KEY.replace(b"data/", b"data/d00/"), 1)
    ),
    "unterminated-last-record": _content(lambda p: p[:-1]),
    "cut-mid-record": _content(lambda p: p[:-10]),
    "no-header": _content(lambda p: p.split(b"\n", 1)[1]),
    # The product's bytes, the report left as Swath wrote it.
    "truncated-10-bytes": _raw(lambda b: b[:-10], correct_bytes=False),
    "one-byte-appended": _raw(lambda b: b + b"\n", correct_bytes=False),
    # The report: completeness, freshness, identity, counters.
    "report-stopped": _text_report(_set("outcome.status", "stopped")),
    "report-incomplete": _text_report(_set("outcome.complete", False)),
    "report-exit-3": _text_report(_set("outcome.exit_code", 3)),
    "report-unreadable": _text_report(_set("outcome.unreadable", 1)),
    "report-resumed": _text_report(_set("invocation.resume", True)),
    "report-filtered-rows": _text_report(_set("output.rows_filtered", 1)),
    "report-retained-rows": _text_report(_set("output.rows_retained", 1)),
    "report-versions-schema": _text_report(_set("invocation.schema_id", "swath/s3-versions/v1")),
    "report-not-s3": _text_report(_set("invocation.source", "gs://other")),
    "report-other-release": _text_report(_set("build.version", "0.5.0")),
    "report-version-2": _text_report(_set("report_version", 2)),
    "report-include-filter": _text_report(_argv_plus("--include=*.bin")),
    "report-all-versions": _text_report(_argv_plus("--all-versions=true")),
    "report-rows-off": _text_report(lambda r: r["output"]["text"].__setitem__("rows", 317)),
    "report-bytes-off": _text_report(lambda r: r["output"]["text"].__setitem__("bytes", 1)),
    "report-format-jsonl": _text_report(_set("output.text.format", "jsonl")),
    "hour-99": _content(lambda p: re.sub(rb"T\d\d:", b"T99:", p, count=1)),
    "february-30": _content(lambda p: p.replace(b"2026-12-16T", b"2026-02-30T", 1)),
    "five-fraction-digits": _content(lambda p: p.replace(b".000000Z", b".00000Z", 1)),
    "bad-escape-in-unprojected-column": _content(
        lambda p: p.replace(b"FULL_OBJECT\n", b"FULL\\qOBJECT\n", 1)
    ),
    "last-row-dropped-text-counters-adjusted": _drop_last_row,
    "report-other-source": _text_report(_set("invocation.source", "s3://other")),
    "report-other-positional": _text_report(
        lambda r: r["invocation"]["argv"].__setitem__(-1, "s3://other")
    ),
    "report-unreadable-false": _text_report(_set("outcome.unreadable", False)),
    "report-version-true": _text_report(_set("report_version", True)),
    "report-exit-code-false": _text_report(_set("outcome.exit_code", False)),
    "report-resumable": _text_report(_set("outcome.resumable", True)),
    "size-changed-same-length": _content(lambda p: p.replace(b"\t6\t", b"\t7\t", 1)),
    "year-0001": _content(lambda p: p.replace(b"2026-12-16T", b"0001-01-01T")),
    "report-closed-early": lambda native, mode: shutil.copy(
        SWATH_OBSERVED / "closed-early/native/swath-report.json", native / "swath-report.json"
    ),
}

SWATH_ZST_PAYLOADS: dict[str, Any] = {
    "zst-without-final-checksum-byte": _raw(lambda b: b[:-1], correct_bytes=True),
    "zst-checksum-flipped": _raw(lambda b: b[:-1] + bytes([b[-1] ^ 0xFF]), correct_bytes=True),
    "zst-frame-without-checksum": lambda native, mode: _swath_store(
        native, mode, _swath_plain(native, mode), checksum=False
    ),
    "zst-second-frame-cut": _raw(lambda b: b + b[: len(b) // 2], correct_bytes=True),
}

SWATH_TEXT_CASES = [
    (mode, name)
    for mode in sorted(SWATH_TEXT_PRODUCTS)
    for name in sorted(SWATH_TEXT_PAYLOADS)
    + (sorted({**SWATH_ZST_PAYLOADS, **SWATH_ZST_VALID}) if mode == "list-tsv-zst" else [])
]
SWATH_ACCEPTED = {"valid", "year-0001", *SWATH_ZST_VALID}

SWATH_TEXT_REASONS: dict[str, str | dict[str, str]] = {
    "escaped-tab-in-key": "key contains",
    "malformed-hex": "unknown escape in Swath TSV field: b'ctrl",
    "uppercase-hex": "unknown escape in Swath TSV field: b'del",
    "dangling-backslash": "dangling backslash",
    "null-key": "null key",
    "bad-timestamp": "not a Swath UTC time: '2026-12-16 ",
    "non-ascii-storage-class": "storage_class is not ASCII",
    "extra-field": "fields where the header names",
    "blank-line": "blank line",
    "key-over-1024-bytes": "exceeds the S3 schema",
    "unterminated-last-record": "no terminating LF",
    "cut-mid-record": "no terminating LF",
    "no-header": "header repeats a column",
    "truncated-10-bytes": {"list-tsv": "no terminating LF", "list-tsv-zst": "inside a frame"},
    "one-byte-appended": {"list-tsv": "blank line", "list-tsv-zst": "not a Zstandard frame"},
    "hour-99": "not a valid instant: '2026-12-16T99:",
    "february-30": "not a valid instant: '2026-02-30T",
    "five-fraction-digits": ".00000Z'",
    "bad-escape-in-unprojected-column": "unknown escape in Swath TSV field: b'FULL",
    "last-row-dropped-text-counters-adjusted": "output.rows_emitted is 318",
    "size-changed-same-length": "output.object_bytes",
    "report-stopped": "status 'stopped'",
    "report-incomplete": "complete False",
    "report-exit-3": "exit_code 3",
    "report-exit-code-false": "exit_code False",
    "report-unreadable": "unreadable 1",
    "report-unreadable-false": "unreadable False",
    "report-resumable": "resumable True",
    "report-resumed": "resumed run",
    "report-filtered-rows": "'rows_filtered': 1",
    "report-retained-rows": "'rows_retained': 1",
    "report-versions-schema": "invocation.schema_id",
    "report-not-s3": "is not the listed address",
    "report-other-source": "is not the listed address",
    "report-other-positional": "is not the listed address",
    "report-other-release": "not written by swath",
    "report-version-2": "report_version is not 1",
    "report-version-true": "report_version is not 1",
    "report-include-filter": "argv carries include",
    "report-all-versions": "argv carries all-versions",
    "report-rows-off": "output.text.rows is 317",
    "report-bytes-off": "output.text.bytes is 1",
    "report-format-jsonl": "output.text is 'jsonl'",
    "report-closed-early": "status 'stopped'",
    "zst-without-final-checksum-byte": "ends inside a frame",
    "zst-checksum-flipped": "does not decode",
    "zst-frame-without-checksum": "no content checksum",
    "zst-second-frame-cut": "ends inside a frame",
}
"""Why each text payload is refused; per mode where the plain and compressed
products fail differently (a cut record or a cut frame, a stray byte or a
stray frame)."""


def _swath_count(mode: str, native: Path, prefix: str) -> tuple[str, object]:
    adapter = load_adapter(REPO, "swath")
    data = b"" if mode == "list-dataset" else (native / SWATH_TEXT_PRODUCTS[mode]).read_bytes()
    try:
        return "accept", adapter.count_rows(data, mode, prefix, str(native))
    except Exception as exc:
        return "refuse", str(exc)


def _swath_normalize(mode: str, native: Path, prefix: str) -> tuple[str, object]:
    where = (
        ["--dataset", str(native / "listing")]
        if mode == "list-dataset"
        else ["--input", str(native / SWATH_TEXT_PRODUCTS[mode])]
    )
    done = subprocess.run(
        [str(adapter_path("swath")), mode, prefix, *where],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        check=False,
    )
    if done.returncode == 0:
        return "accept", len(done.stdout.splitlines())
    return "refuse", done.stderr.decode(errors="replace")


SWATH_VERIFIER_ONLY = {
    "part-digest": len(SWATH_KEYS),
    "footer-without-stamps": len(SWATH_KEYS),
    "footer-key-not-required": len(SWATH_KEYS),
    "rows-outside-part-bounds": 2 * len(SWATH_KEYS),
    "wrong-max-key": len(SWATH_KEYS),
}
"""Dataset payloads only ``normalize`` refuses, with the count the worker
returns for each. The worker's dataset count is cardinality from Parquet
metadata, checked against the manifest and the run report; it does not hash the
parts or read their rows, so a wrong digest, footer or row passes it and is the
verifier's to refuse."""


def _swath_agree(
    mode: str,
    native: Path,
    prefix: str = "",
    rows: int | None = None,
    reason: str | tuple[str, ...] = "",
    verifier_only: int | None = None,
) -> str:
    """Both entry points' outcome, which must be the same. For a dataset defect
    at the row or byte level, ``verifier_only`` is the count the worker returns:
    the count must accept with exactly that many rows, and the outcome is
    ``normalize``'s, which must refuse."""
    counted = _swath_count(mode, native, prefix)
    normalized = _swath_normalize(mode, native, prefix)
    if verifier_only is not None and mode == "list-dataset":
        assert counted == ("accept", verifier_only), counted
        assert normalized[0] == "refuse", normalized
        if reason:
            reasons = (reason,) if isinstance(reason, str) else reason
            assert any(text in str(normalized[1]) for text in reasons), (reasons, normalized)
        return "refuse"
    assert counted[0] == normalized[0], (counted, normalized)
    if counted[0] == "refuse" and reason:
        reasons = (reason,) if isinstance(reason, str) else reason
        assert any(text in str(counted[1]) for text in reasons), (reasons, counted[1])
        assert any(text in str(normalized[1]) for text in reasons), (reasons, normalized[1])
    if counted[0] == "accept":
        assert counted[1] == normalized[1] == (len(SWATH_KEYS) if rows is None else rows)
    return counted[0]


@pytest.mark.parametrize(("mode", "name"), SWATH_TEXT_CASES)
def test_swath_count_and_normalize_agree_on_every_text_payload(
    tmp_path: Path, mode: str, name: str
) -> None:
    native = _swath_sink(tmp_path, mode)
    damage = {**SWATH_TEXT_PAYLOADS, **SWATH_ZST_PAYLOADS, **SWATH_ZST_VALID}[name]
    damage(native, mode)
    expected = SWATH_TEXT_REASONS.get(name, "")
    reason = expected[mode] if isinstance(expected, dict) else expected
    outcome = _swath_agree(mode, native, reason=reason)
    assert outcome == ("accept" if name in SWATH_ACCEPTED else "refuse")
    assert name in SWATH_ACCEPTED or reason, f"{name} names no expected refusal reason"


@pytest.mark.parametrize("mode", [*sorted(SWATH_TEXT_PRODUCTS), "list-dataset"])
def test_swath_count_and_normalize_refuse_keys_outside_the_listed_prefix(
    tmp_path: Path, mode: str
) -> None:
    native = _swath_sink(tmp_path, mode)
    assert _swath_agree(mode, native, "data/") == "refuse"


def test_swath_plain_tsv_without_its_report_is_the_one_stated_asymmetry(
    tmp_path: Path,
) -> None:
    """The worker always holds the sink and refuses a text product with no
    report. The verifier hands ``list-tsv`` a decompressed copy outside the
    sink, where no report can be found, so ``normalize`` cannot require one
    for that mode. This pins that single disagreement so it cannot widen
    unnoticed; ``list-tsv-zst``, staged in its sink, agrees (below)."""
    native = _swath_sink(tmp_path, "list-tsv")
    (native / "swath-report.json").unlink()
    assert _swath_count("list-tsv", native, "")[0] == "refuse"
    assert _swath_normalize("list-tsv", native, "") == ("accept", len(SWATH_KEYS))


def test_swath_zst_without_its_report_is_refused_by_both(tmp_path: Path) -> None:
    native = _swath_sink(tmp_path, "list-tsv-zst")
    (native / "swath-report.json").unlink()
    assert _swath_agree("list-tsv-zst", native) == "refuse"


def _two_parts(native: Path, *, overlapping: bool) -> None:
    """Name the observed part twice, as a second part with its own entry."""
    listing = native / "listing"
    shutil.copy(listing / "data/part-00000.parquet", listing / "data/part-00001.parquet")

    def second(manifest: dict[str, Any]) -> None:
        entry = dict(manifest["parts"][0], path="data/part-00001.parquet")
        if not overlapping:
            entry["min_key_base64"] = base64.b64encode(b"zz-after-1").decode()
            entry["max_key_base64"] = base64.b64encode(b"zz-after-2").decode()
        manifest["parts"].append(entry)

    _manifest(native, second)
    size = (listing / "data/part-00000.parquet").stat().st_size
    for name in ("rows_fetched", "rows_emitted", "rows_committed", "rows_durable"):
        _report(native, _set(f"output.{name}", 2 * len(SWATH_KEYS)))
    _report(native, _set("output.parts_written", 2))
    _report(native, _set("output.output_bytes", 2 * size))


def _bad_ids(native: Path) -> None:
    for path in (native / "swath-report.json", native / "listing/run.json"):
        _rewrite_json(path, _set("attempt.id", "not-hex"))


def _glob_part_path(native: Path) -> None:
    """A junk file whose name is a glob matching the real part, named by the
    manifest with its own correct size and digest."""
    junk = native / "listing/data/part-0000[0].parquet"
    junk.write_bytes(b"not parquet")
    digest = hashlib.sha256(junk.read_bytes()).hexdigest()
    _manifest(native, _part("path", "data/part-0000[0].parquet"))
    _manifest(native, _part("sha256", digest))
    _manifest(native, _part("bytes", junk.stat().st_size))


def _foreign_part(native: Path, *, stamps: bool) -> None:
    """Replace the part with a DuckDB-written file of the same rows: the bytes
    and digest are corrected, the footer is not Swath's."""
    import duckdb

    part = native / "listing/data/part-00000.parquet"
    staged = part.with_suffix(".src")
    part.rename(staged)
    metadata = (
        ", KV_METADATA {"
        + ", ".join(f"'{key}': '{value}'" for key, value in FOOTER_STAMPS.items())
        + "}"
        if stamps
        else ""
    )
    duckdb.connect().execute(
        f"COPY (SELECT * FROM read_parquet('{staged}')) TO '{part}' (FORMAT parquet{metadata})"
    )
    staged.unlink()
    digest = hashlib.sha256(part.read_bytes()).hexdigest()
    size = part.stat().st_size
    _manifest(native, _part("sha256", digest))
    _manifest(native, _part("bytes", size))
    _report(native, lambda r: r["output"].__setitem__("output_bytes", size))


FOOTER_STAMPS = {
    "seekparquet.format_version": "0",
    "seekparquet.draft_revision": "1",
    "seekparquet.schema_id": "swath/s3-objects/v1",
    "seekparquet.key_column": "key",
    "seekparquet.key_unique": "true",
}


def _swath_extension(change: Any) -> Any:
    return lambda n: _manifest(n, lambda m: change(m["extensions"]["swath"]))


SWATH_DATASET_PAYLOADS: dict[str, Any] = {
    "valid": lambda native: None,
    **{name: damage for name, (damage, _message) in SWATH_DATASET_REFUSALS.items()},
    "key-not-unique": lambda n: _manifest(n, lambda m: m["key"].__setitem__("unique", False)),
    "draft-revision-true": lambda n: _manifest(n, lambda m: m.__setitem__("draft_revision", True)),
    "missing-min-key": lambda n: _manifest(n, lambda m: m["parts"][0].pop("min_key_base64")),
    "wrong-max-key": lambda n: _manifest(n, _part("max_key_base64", "enplbmQ=")),
    "scope-contradicts-source": _swath_extension(
        lambda x: x["scope"].update({"kind": "prefix", "prefix": "data/"})
    ),
    "written-by-other-release": _swath_extension(
        lambda x: x["written_by"].__setitem__("version", "0.5.0")
    ),
    "overlapping-parts": lambda n: _two_parts(n, overlapping=True),
    "rows-outside-part-bounds": lambda n: _two_parts(n, overlapping=False),
    "footer-without-stamps": lambda n: _foreign_part(n, stamps=False),
    "footer-key-not-required": lambda n: _foreign_part(n, stamps=True),
    "report-other-source": lambda n: _report(n, _set("invocation.source", "s3://other")),
    "report-other-attempt": lambda n: _rewrite_json(
        n / "swath-report.json", _set("attempt.id", "0" * 32)
    ),
    "report-resumed": lambda n: _report(n, _set("invocation.resume", True)),
    "report-filtered-rows": lambda n: _report(n, _set("output.rows_filtered", 1)),
    "report-versions-schema": lambda n: _report(
        n, _set("invocation.schema_id", "swath/s3-versions/v1")
    ),
    "report-output-bytes-off": lambda n: _report(n, _set("output.output_bytes", 1)),
    "report-object-bytes-off": lambda n: _report(n, _set("output.committed_object_bytes", 1)),
    "report-exit-3": lambda n: _report(n, _set("outcome.exit_code", 3)),
    "run-json-missing": lambda n: (n / "listing/run.json").unlink(),
    "run-json-stopped": lambda n: _rewrite_json(
        n / "listing/run.json",
        lambda r: r["outcome"].update(
            {"status": "stopped", "complete": False, "stop_reason": "downstream_closed"}
        ),
    ),
    "report-and-run-json-bad-ids": lambda n: _bad_ids(n),
    "glob-part-path": _glob_part_path,
    "coverage-unreadable-false": _swath_extension(
        lambda x: x["coverage"].__setitem__("unreadable", False)
    ),
    "published-before-attempt": _swath_extension(
        lambda x: x.__setitem__("published_at", "2026-12-15T12:00:00.000000Z")
    ),
    "published-not-a-time": _swath_extension(lambda x: x.__setitem__("published_at", "yesterday")),
    "extra-key-member": lambda n: _manifest(n, lambda m: m["key"].__setitem__("order", "asc")),
    "extra-manifest-member": lambda n: _manifest(n, lambda m: m.__setitem__("note", "x")),
    "extra-part-member": lambda n: _manifest(n, _part("note", "x")),
    "report-rows-fetched-off": lambda n: _report(n, _set("output.rows_fetched", 319)),
    "report-parts-written-off": lambda n: _report(n, _set("output.parts_written", 2)),
    "extra-manifest-at-sink-root": lambda n: (n / "manifest.json").write_text("{}"),
}


SWATH_DATASET_REASONS: dict[str, str | tuple[str, ...]] = {
    **{name: message.decode() for name, (_damage, message) in SWATH_DATASET_REFUSALS.items()},
    # The verifier reads the footer; the count reads the parts' metadata.
    "part-rows": (
        "holds 318 rows; the manifest records 1",
        "footer rows 318 and row-group rows 318; the manifest records 1",
    ),
    "key-not-unique": "key declaration",
    "draft-revision-true": "draft revision 1",
    "missing-min-key": "manifest parts[0] members are",
    "wrong-max-key": "manifest bounds",
    "scope-contradicts-source": "contradicts its scope",
    "written-by-other-release": "not written by swath",
    "overlapping-parts": "does not start after",
    "rows-outside-part-bounds": "does not sort after",
    "footer-without-stamps": "footer stamps",
    "footer-key-not-required": "not physically required",
    "report-other-source": "is not the listed address",
    "report-other-attempt": "differs from the run report in attempt",
    "report-resumed": "resumed run",
    "report-filtered-rows": "'rows_filtered': 1",
    "report-versions-schema": "invocation.schema_id",
    "report-output-bytes-off": "output.output_bytes is 1",
    "report-object-bytes-off": "output.committed_object_bytes is 1",
    "report-exit-3": "exit_code 3",
    "run-json-missing": "run.json is missing",
    "run-json-stopped": "differs from the run report in outcome",
    "report-and-run-json-bad-ids": "128-bit hex",
    "glob-part-path": "not the fresh writer's",
    "coverage-unreadable-false": "coverage.unreadable is not int",
    "published-before-attempt": "do not fall inside",
    "published-not-a-time": "published_at is not a Swath UTC time",
    "extra-key-member": "key declaration",
    "extra-manifest-member": "manifest members",
    "extra-part-member": "manifest parts[0] members are",
    "report-rows-fetched-off": "'rows_fetched': 319",
    "report-parts-written-off": "output.parts_written is 2",
}


@pytest.mark.parametrize("name", sorted(SWATH_DATASET_PAYLOADS))
def test_swath_count_and_normalize_agree_on_every_dataset_payload(
    tmp_path: Path, name: str
) -> None:
    native = _swath_sink(tmp_path, "list-dataset")
    SWATH_DATASET_PAYLOADS[name](native)
    accepted = {"valid", "extra-manifest-at-sink-root"}
    reason = SWATH_DATASET_REASONS.get(name, "")
    outcome = _swath_agree(
        "list-dataset", native, reason=reason, verifier_only=SWATH_VERIFIER_ONLY.get(name)
    )
    assert outcome == ("accept" if name in accepted else "refuse")
    assert name in accepted or reason, f"{name} names no expected refusal reason"


# ── swath: real v0.6.0 products at the edges ────────────────────────────────

SWATH_PREFIXES = REPO / "tools/swath/receipts/observations-v0.6.0/prefix-scopes-2026-12-16"
SWATH_EDGES = REPO / "tools/swath/receipts/observations-v0.6.0/edge-products-2026-12-16"


def _swath_copy(source: Path, tmp_path: Path) -> Path:
    native = tmp_path / "native"
    shutil.copytree(source / "native", native)
    return native


@pytest.mark.parametrize("mode", [*sorted(SWATH_TEXT_PRODUCTS), "list-dataset"])
@pytest.mark.parametrize(
    ("observed", "requested", "accepted"),
    [
        ("empty", "nothing-here/", True),
        ("keys", "data/d01/", True),
        # The same products offered for a prefix they do not list.
        ("empty", "data/d01/", False),
        ("keys", "data/", False),
        ("keys", "", False),
    ],
)
def test_swath_a_product_answers_only_for_the_prefix_it_lists(
    tmp_path: Path, mode: str, observed: str, requested: str, accepted: bool
) -> None:
    native = _swath_copy(SWATH_PREFIXES / observed / mode, tmp_path)
    rows = 0 if observed == "empty" else 30
    outcome = _swath_agree(mode, native, requested, rows=rows)
    assert outcome == ("accept" if accepted else "refuse")


@pytest.mark.parametrize("mode", [*sorted(SWATH_TEXT_PRODUCTS), "list-dataset"])
def test_swath_a_prefix_starting_with_a_dash_through_the_harness_invocation(
    tmp_path: Path, mode: str
) -> None:
    """``adapters.normalize_to_path`` builds ``normalize.py MODE PREFIX --input|
    --dataset ...``; a prefix such as ``-a/`` must reach the capsule as the
    prefix, not as an option."""
    from benchmark import adapters

    native = _swath_copy(SWATH_EDGES / "dash-a" / mode, tmp_path)
    adapter_dir = REPO / "tools/swath/adapter"
    manifest = adapters.mode_manifest(adapter_dir, "swath", mode)
    product = native / manifest.product_file
    out = tmp_path / "normalized.txt"
    dataset = product if manifest.product_channel == "dataset" else None
    adapters.normalize_to_path(
        adapter_dir,
        "swath",
        mode,
        "-a/",
        out,
        input_path=None if dataset else product,
        dataset=dataset,
    )
    keys = [record.key for record in read_records(io.BytesIO(out.read_bytes()))]
    assert keys == [b"-a/one", b"-a/two", b"-a/x-y"]
    countable = tmp_path / "stdout.log" if dataset else product
    countable.touch()
    assert adapters.count_rows(adapter_dir, "swath", mode, "-a/", countable, native) == 3
    assert _swath_agree(mode, native, "-a/", rows=3) == "accept"


@pytest.mark.parametrize("mode", [*sorted(SWATH_TEXT_PRODUCTS), "list-dataset"])
def test_swath_a_correctly_hashed_row_the_contract_cannot_carry_is_read_and_refused(
    tmp_path: Path, mode: str
) -> None:
    """A real product holding a key with a TAB byte, every digest intact. The
    verifier reads the rows and refuses it at the contract, and so does the
    worker's count of a text product; the worker's count of a dataset reads
    only metadata and returns its two rows."""
    native = _swath_copy(SWATH_EDGES / "tab" / mode, tmp_path)
    dataset = mode == "list-dataset"
    outcome = _swath_agree(
        mode, native, "tab/", reason="key contains", verifier_only=2 if dataset else None
    )
    assert outcome == "refuse"


def test_swath_dataset_count_is_the_manifest_and_report_total(tmp_path: Path) -> None:
    """The worker's dataset count: DuckDB's count over the parts the manifest
    names, which must equal the manifest's total, itself checked against the run
    report. A report whose counters disagree with the manifest is refused, and so
    is a part DuckDB cannot read, though its size matches the manifest."""
    adapter = load_adapter(REPO, "swath")
    native = _swath_sink(tmp_path / "good", "list-dataset")
    assert adapter.count_rows(b"", "list-dataset", "", str(native)) == len(SWATH_KEYS)

    native = _swath_sink(tmp_path / "report", "list-dataset")
    _report(native, _set("output.rows_committed", len(SWATH_KEYS) + 1))
    with pytest.raises(Exception, match=r"output\.rows_committed is 319; the product holds 318"):
        adapter.count_rows(b"", "list-dataset", "", str(native))

    native = _swath_sink(tmp_path / "manifest", "list-dataset")
    _part_rows_one(native)
    with pytest.raises(Exception, match="footer rows 318 and row-group rows 318; the manifest"):
        adapter.count_rows(b"", "list-dataset", "", str(native))

    native = _swath_sink(tmp_path / "unreadable", "list-dataset")
    part = native / "listing/data/part-00000.parquet"
    part.write_bytes(b"\0" * part.stat().st_size)
    with pytest.raises(Exception, match="a part is unreadable"):
        adapter.count_rows(b"", "list-dataset", "", str(native))


def _row_group_says_319(native: Path) -> None:
    """Rewrite only the row group's row count in the part's footer, 318 to 319,
    and make the manifest and the run report say 319. The footer's file-level
    row count and the key column's value count stay 318. In the Thrift compact
    footer each of those counts is the field header ``0x16`` and the zigzag
    varint of 318, ``fc 04``; the row group's is the last, and 319 encodes in as
    many bytes (``fe 04``), so nothing else moves."""
    part = native / "listing/data/part-00000.parquet"
    data = bytearray(part.read_bytes())
    length = int.from_bytes(data[-8:-4], "little")
    footer = len(data) - 8 - length
    at = bytes(data[footer:-8]).rindex(b"\x16\xfc\x04")
    data[footer + at + 1 : footer + at + 3] = b"\xfe\x04"
    part.write_bytes(bytes(data))
    _manifest(native, _part("rows", 319))
    _manifest(native, _part("sha256", hashlib.sha256(bytes(data)).hexdigest()))
    for name in ("rows_fetched", "rows_emitted", "rows_committed", "rows_durable"):
        _report(native, _set(f"output.{name}", 319))


def test_swath_dataset_count_refuses_parquet_metadata_that_disagrees(tmp_path: Path) -> None:
    """DuckDB's ``count(*)`` takes the row groups' counts: with only the row
    group saying 319, it returns 319, agreeing with the manifest and the report.
    The count checks every column chunk against its row group and refuses."""
    import duckdb

    native = _swath_sink(tmp_path, "list-dataset")
    _row_group_says_319(native)
    part = str(native / "listing/data/part-00000.parquet")
    connection = duckdb.connect()
    assert connection.execute(
        "SELECT num_rows FROM parquet_file_metadata(?)", [part]
    ).fetchall() == [(318,)]
    assert connection.execute(
        "SELECT row_group_num_rows, num_values FROM parquet_metadata(?) "
        "WHERE path_in_schema = 'key'",
        [part],
    ).fetchall() == [(319, 318)]
    assert connection.execute("SELECT count(*) FROM read_parquet(?)", [part]).fetchall() == [(319,)]
    reason = (
        "9 column chunks record a value count other than their row group's row count",
        "holds 318 rows; the manifest records 319",
    )
    assert _swath_agree("list-dataset", native, reason=reason) == "refuse"


def _zigzag(value: int) -> bytes:
    """A non-negative i64 as the Thrift compact protocol writes it."""
    number, out = value << 1, bytearray()
    while number >= 0x80:
        out.append(number & 0x7F | 0x80)
        number >>= 7
    return bytes([*out, number])


def _metadata(part: Path) -> tuple[int, list[tuple[int, int, str, int]]]:
    import duckdb

    connection = duckdb.connect()
    (rows,) = connection.execute(
        "SELECT num_rows FROM parquet_file_metadata(?)", [str(part)]
    ).fetchone() or (None,)
    chunks = connection.execute(
        "SELECT row_group_id, row_group_num_rows, path_in_schema, num_values "
        "FROM parquet_metadata(?) ORDER BY row_group_id, column_id",
        [str(part)],
    ).fetchall()
    return rows, chunks


def _patch_footer_count(part: Path, old: int, new: int, changed: Callable[[Any], bool]) -> None:
    """Rewrite one i64 count in the part's Thrift footer from ``old`` to ``new``
    (same encoded length): the occurrence after which ``changed`` holds of the
    metadata DuckDB reads. Each count is the field header ``0x16`` and its
    varint, so the one meant is found by trying each in turn."""
    data = part.read_bytes()
    assert len(_zigzag(old)) == len(_zigzag(new))
    length = int.from_bytes(data[-8:-4], "little")
    footer = len(data) - 8 - length
    needle = b"\x16" + _zigzag(old)
    at = data.find(needle, footer)
    while 0 <= at < len(data) - 8:
        patched = data[: at + 1] + _zigzag(new) + data[at + 1 + len(_zigzag(new)) :]
        part.write_bytes(patched)
        if changed(_metadata(part)):
            return
        at = data.find(needle, at + 1)
    part.write_bytes(data)
    raise AssertionError(f"no footer count {old} whose change to {new} has the effect asked")


def _say_rows(native: Path, rows: int) -> None:
    """The manifest entry's rows and digest, and the reports' row counters."""
    part = native / "listing/data/part-00000.parquet"
    _manifest(native, _part("rows", rows))
    _manifest(native, _part("sha256", hashlib.sha256(part.read_bytes()).hexdigest()))
    for name in ("rows_fetched", "rows_emitted", "rows_committed", "rows_durable"):
        _report(native, _set(f"output.{name}", rows))


def _duckdb_count(part: Path) -> int:
    import duckdb

    row = duckdb.connect().execute("SELECT count(*) FROM read_parquet(?)", [str(part)]).fetchone()
    assert row is not None
    return int(row[0])


def test_swath_dataset_count_checks_every_column_of_every_row_group(tmp_path: Path) -> None:
    """A 6,144-row part in three row groups. Row group 0 claims one extra row,
    row group 1's key column one extra value, and the footer, manifest and
    reports say 6,145: the footer's count, the groups' sum and the key column's
    sum all agree at 6,145, and ``count(*)`` returns it. Checked per row group,
    group 0's columns and group 1's key disagree with their group, and the count
    refuses."""
    native = _swath_sink(tmp_path, "list-dataset")
    part = native / "listing/data/part-00000.parquet"
    import duckdb

    staged = part.with_suffix(".src")
    part.rename(staged)
    duckdb.connect().execute(
        f"COPY (SELECT s.* FROM read_parquet('{staged}') s, range(20) "
        f"LIMIT 6144) TO '{part}' (FORMAT parquet, ROW_GROUP_SIZE 2048)"
    )
    staged.unlink()
    _manifest(native, _part("bytes", part.stat().st_size))
    _report(native, _set("output.output_bytes", part.stat().st_size))
    _say_rows(native, 6144)
    adapter = load_adapter(REPO, "swath")
    assert adapter.count_rows(b"", "list-dataset", "", str(native)) == 6144
    assert {group for group, rows, *_ in _metadata(part)[1] if rows == 2048} == {0, 1, 2}

    _patch_footer_count(part, 2048, 2049, lambda m: m[1][0][1] == 2049)
    _patch_footer_count(
        part, 2048, 2049, lambda m: any(c[:1] == (1,) and c[2:] == ("key", 2049) for c in m[1])
    )
    _patch_footer_count(part, 6144, 6145, lambda m: m[0] == 6145)
    _say_rows(native, 6145)
    rows, chunks = _metadata(part)
    keys = sum(values for _group, _rows, path, values in chunks if path == "key")
    groups = sum({group: rows for group, rows, *_ in chunks}.values())
    assert (rows, groups, keys, _duckdb_count(part)) == (6145, 6145, 6145, 6145)
    with pytest.raises(Exception, match="column chunks record a value count other than"):
        adapter.count_rows(b"", "list-dataset", "", str(native))


def test_swath_dataset_count_checks_every_column_not_only_the_key(tmp_path: Path) -> None:
    """The footer's count, the row group's count and the key column's value
    count all changed from 318 to 319, the other eight columns left at 318, and
    the manifest and reports saying 319: ``count(*)`` returns 319, and the
    eight other columns' chunks make the count refuse."""
    native = _swath_sink(tmp_path, "list-dataset")
    part = native / "listing/data/part-00000.parquet"
    _patch_footer_count(part, 318, 319, lambda m: m[0] == 319)
    _patch_footer_count(part, 318, 319, lambda m: m[1][0][1] == 319)
    _patch_footer_count(part, 318, 319, lambda m: any(c[2:] == ("key", 319) for c in m[1]))
    _say_rows(native, 319)
    rows, chunks = _metadata(part)
    assert rows == 319 and _duckdb_count(part) == 319
    assert sorted(values for *_, values in chunks) == [318] * 8 + [319]
    adapter = load_adapter(REPO, "swath")
    with pytest.raises(Exception, match="8 column chunks record a value count other than"):
        adapter.count_rows(b"", "list-dataset", "", str(native))


def test_swath_a_multi_part_dataset_is_read_part_by_part(tmp_path: Path) -> None:
    native = _swath_copy(SWATH_EDGES / "many" / "list-dataset", tmp_path)
    parts = json.loads((native / "listing/manifest.json").read_text())["parts"]
    assert [part["path"] for part in parts] == [f"data/part-{n:05d}.parquet" for n in range(3)]
    assert _swath_agree("list-dataset", native, "many/", rows=250) == "accept"


class _Schema:
    """A stand-in for the DuckDB connection's footer queries: it answers with
    chosen schema rows and valid stamps, isolating the schema walk from the
    stamps, the file and the rows."""

    def __init__(self, nodes: list[tuple[Any, ...]]) -> None:
        self.nodes = nodes

    def execute(self, sql: str, _params: object = None) -> Any:
        rows: list[tuple[Any, ...]]
        if "parquet_kv_metadata" in sql:
            rows = [(key.encode(), value.encode()) for key, value in FOOTER_STAMPS.items()]
        elif "parquet_schema" in sql:
            rows = self.nodes
        else:
            rows = [(1,)]
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: rows[0])


def _leaf(name: str, required: bool = False) -> tuple[Any, ...]:
    if name == "size":
        return (name, "INT64", "OPTIONAL", None, "INT_64", "IntType(bitWidth=@, isSigned=1)")
    if name == "last_modified":
        logical = "TimestampType(isAdjustedToUTC=1, unit=TimeUnit(MICROS=MicroSeconds()))"
        return (name, "INT64", "OPTIONAL", None, "TIMESTAMP_MICROS", logical)
    repetition = "REQUIRED" if required else "OPTIONAL"
    return (name, "BYTE_ARRAY", repetition, None, "UTF8", "StringType()")


SWATH_REGISTERED = [
    "key",
    "size",
    "last_modified",
    "etag",
    "storage_class",
    "owner_id",
    "owner_display_name",
    "checksum_algorithm",
    "checksum_type",
]


def _check_schema(nodes: list[tuple[Any, ...]]) -> str:
    module = load_adapter(REPO, "swath")
    part = SimpleNamespace(path=Path("p"), relative="data/part-00000.parquet", rows=1)
    try:
        module.Part.check_footer(part, _Schema(nodes), Path("p"))
    except module.SwathOutputError as exc:
        return str(exc)
    return "accept"


def test_swath_schema_binding_accepts_unknown_columns_and_refuses_collisions() -> None:
    fields = [_leaf(name, name == "key") for name in SWATH_REGISTERED]
    root = ("swath_listing", None, None, None, None, None)

    def tree(*nodes: tuple[Any, ...], top: int) -> list[tuple[Any, ...]]:
        return [(*root[:3], top, *root[4:]), *nodes]

    assert _check_schema(tree(*fields, top=9)) == "accept"
    # An unknown top-level column is ignored.
    assert _check_schema(tree(*fields, _leaf("note"), top=10)) == "accept"
    # A column named like a registered one under case folding is refused.
    assert "named like 'size'" in _check_schema(tree(*fields, _leaf("SIZE"), top=10))
    # A registered column only inside a group is not the registered column.
    nested = [f for f in fields if f[0] != "owner_id"]
    group = ("metadata", None, "OPTIONAL", 1, None, None)
    found = _check_schema(tree(*nested, group, _leaf("owner_id"), top=9))
    assert "named like 'owner_id'" in found
    # The key must be physically required.
    optional_key = [_leaf("key"), *fields[1:]]
    assert "not physically required" in _check_schema(tree(*optional_key, top=9))


# ── swath: DuckDB reads exactly the bytes hashed ─────────────────────────────


@pytest.mark.parametrize("parent", ["size=42", "storage_class=GLACIER", "etag=xyz", "key=cde"])
def test_swath_a_dataset_under_a_column_named_directory_reads_its_own_values(
    tmp_path: Path, parent: str
) -> None:
    """A directory named like ``column=value`` must not become a column."""
    native = _swath_sink(tmp_path / parent, "list-dataset")
    done = _swath_dataset(native)
    assert done.returncode == 0, done.stderr
    assert done.stdout == (SWATH_OBSERVED / "normalized.txt").read_bytes()
    assert _swath_agree("list-dataset", native) == "accept"


def test_swath_a_dataset_under_a_glob_shaped_directory_reads_its_own_part(
    tmp_path: Path,
) -> None:
    """``evidence[1]`` is a glob that matches ``evidence1``: the part read must be
    the part hashed, not its sibling's."""
    native = _swath_sink(tmp_path / "evidence[1]", "list-dataset")
    sibling = tmp_path / "evidence1" / "native"
    shutil.copytree(SWATH_PREFIXES / "keys/list-dataset/native", sibling)
    done = _swath_dataset(native)
    assert done.returncode == 0, done.stderr
    assert done.stdout == (SWATH_OBSERVED / "normalized.txt").read_bytes()
    assert _swath_agree("list-dataset", native) == "accept"


# ── swath: any prefix reaches the capsule as the prefix ──────────────────────

WRONG_PREFIX = ("lies outside the listed prefix", "the harness asked for")
SWATH_OPTIONS = REPO / "tools/swath/receipts/observations-v0.6.0/option-prefixes-2026-12-16"
SWATH_OPTION_PREFIXES = {
    "--input": ("opt-input", 1),
    "--dataset": ("opt-dataset", 1),
    "--config": ("opt-config", 2),
    "--help": ("opt-help", 1),
    "-h": ("opt-h", 1),
    "--config=x/": ("opt-config-assign", 1),
}


@pytest.mark.parametrize("mode", [*sorted(SWATH_TEXT_PRODUCTS), "list-dataset"])
@pytest.mark.parametrize("prefix", sorted(SWATH_OPTION_PREFIXES))
def test_swath_option_shaped_prefixes_through_the_harness_invocation(
    tmp_path: Path, mode: str, prefix: str
) -> None:
    from benchmark import adapters

    directory, rows = SWATH_OPTION_PREFIXES[prefix]
    native = _swath_copy(SWATH_OPTIONS / directory / mode, tmp_path)
    adapter_dir = REPO / "tools/swath/adapter"
    manifest = adapters.mode_manifest(adapter_dir, "swath", mode)
    product = native / manifest.product_file
    dataset = product if manifest.product_channel == "dataset" else None
    out = tmp_path / "normalized.txt"
    adapters.normalize_to_path(
        adapter_dir,
        "swath",
        mode,
        prefix,
        out,
        input_path=None if dataset else product,
        dataset=dataset,
    )
    assert len(out.read_bytes().splitlines()) == rows
    assert _swath_agree(mode, native, prefix, rows=rows) == "accept"
    # The same product offered for a prefix it does not list, option-shaped or not.
    for other in ("--config=x/", "--input", ""):
        if other != prefix:
            assert _swath_agree(mode, native, other, reason=WRONG_PREFIX) == "refuse"


@pytest.mark.parametrize("mode", [*sorted(SWATH_TEXT_PRODUCTS), "list-dataset"])
def test_swath_an_option_shaped_prefix_cannot_select_a_whole_bucket_product(
    tmp_path: Path, mode: str
) -> None:
    native = _swath_sink(tmp_path, mode)
    for prefix in ("--config=x/", "--input", "--dataset", "--help", "-h"):
        assert _swath_agree(mode, native, prefix, reason=WRONG_PREFIX) == "refuse"


# ── swath: early years ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "micros"),
    [
        ("0001-01-01T00:00:00.000000Z", -62135596800000000),
        ("0987-01-01T11:11:12.456000Z", -31020410927544000),
    ],
)
def test_swath_text_and_dataset_render_an_early_year_alike(text: str, micros: int) -> None:
    module = load_adapter(REPO, "swath")
    assert module._mtime(text.encode()) == text[:19] + "Z"
    assert module._epoch_us(micros) == text[:19] + "Z"


# ── swath: real products in years 0000, 0001 and 0987 ───────────────────────

SWATH_EARLY = REPO / "tools/swath/receipts/observations-v0.6.0/early-times-2026-12-16"


@pytest.mark.parametrize("mode", [*sorted(SWATH_TEXT_PRODUCTS), "list-dataset"])
def test_swath_early_years_from_the_release_binary_agree_across_modes(
    tmp_path: Path, mode: str
) -> None:
    native = _swath_copy(SWATH_EARLY / "t" / mode, tmp_path)
    assert _swath_agree(mode, native, "t/", rows=4) == "accept"
    normalized = _swath_normalize(mode, native, "t/")
    assert normalized[0] == "accept"
    done = subprocess.run(
        [
            str(adapter_path("swath")),
            mode,
            "t/",
            *(
                ["--dataset", str(native / "listing")]
                if mode == "list-dataset"
                else ["--input", str(native / SWATH_TEXT_PRODUCTS[mode])]
            ),
        ],
        capture_output=True,
        check=True,
    )
    times = [record.mtime for record in read_records(io.BytesIO(done.stdout))]
    assert times == [
        "0000-12-31T23:30:00Z",
        "0001-01-01T00:00:00Z",
        "0987-01-01T11:11:12Z",
        "2026-12-16T12:00:00Z",
    ]


@pytest.mark.parametrize("mode", [*sorted(SWATH_TEXT_PRODUCTS), "list-dataset"])
def test_swath_years_outside_0000_to_9999_from_the_release_binary_are_refused(
    tmp_path: Path, mode: str
) -> None:
    """The binary writes -0001 and 10000 when an offset carries an instant past
    either end; the contract's four-digit year cannot hold them."""
    native = _swath_copy(SWATH_EARLY / "u" / mode, tmp_path)
    reason = (
        "outside the years 0000 to 9999"
        if mode == "list-dataset"
        else "not a Swath UTC time: '-0001-12-31T23:30:00.000000Z'"
    )
    outcome = _swath_agree(mode, native, "u/", reason=reason, verifier_only=2)
    assert outcome == "refuse"


# ── swath: staging under unusual temporary directories ──────────────────────


@pytest.mark.parametrize("name", ["with space", "ünïcode", "a=b", "glob[1]", "undecodable"])
@pytest.mark.parametrize("observed", ["adapter-modes", "empty"])
def test_swath_staging_works_under_any_writable_temporary_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, observed: str
) -> None:
    """A space, Unicode or ``=`` in TMPDIR is read literally; a glob-shaped one,
    or one that is not valid UTF-8, is passed over for the system's own
    temporary directory. An empty dataset stages nothing. Nothing is left
    behind."""
    import tempfile

    temporary = tmp_path / (os.fsdecode(b"bad\xff") if name == "undecodable" else name)
    temporary.mkdir()
    if observed == "empty":
        native = _swath_copy(SWATH_PREFIXES / "empty/list-dataset", tmp_path / "sink")
        prefix, rows = "nothing-here/", 0
    else:
        native = _swath_sink(tmp_path / "sink", "list-dataset")
        prefix, rows = "", len(SWATH_KEYS)
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))
    assert load_adapter(REPO, "swath").count_rows(b"", "list-dataset", prefix, str(native)) == rows
    done = subprocess.run(
        [
            str(adapter_path("swath")),
            "list-dataset",
            prefix,
            "--dataset",
            str(native / "listing"),
        ],
        capture_output=True,
        check=False,
        env={**os.environ, "TMPDIR": str(temporary)},
    )
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == rows
    assert list(temporary.iterdir()) == []


def test_swath_a_symlinked_text_input_is_judged_by_the_report_beside_its_name(
    tmp_path: Path,
) -> None:
    """The report looked up is the one beside the path the harness named, as the
    worker's count reads it, never the one beside a symlink's target."""
    elsewhere = _swath_copy(SWATH_OBSERVED / "list-tsv-zst", tmp_path / "elsewhere")
    native = _swath_copy(SWATH_OBSERVED / "list-tsv-zst", tmp_path / "sink")
    (native / "listing.tsv.zst").unlink()
    (native / "listing.tsv.zst").symlink_to(elsewhere / "listing.tsv.zst")
    _report(native, lambda r: r["output"]["text"].__setitem__("rows", 1))
    assert _swath_agree("list-tsv-zst", native, reason="output.text.rows is 1") == "refuse"


# ── daft: the launcher's JSON Lines ─────────────────────────────────────────


@pytest.mark.parametrize(
    ("payload", "prefix", "reason"),
    [
        (b'{"path": "s3://b/k", "size": null}\n', "", "size is not an integer"),
        (b'{"path": "s3://b/k", "size": -1}\n', "", "negative"),
        (b'{"path": "s3://b/k", "size": true}\n', "", "size is not an integer"),
        (b'{"path": "s3://b/k", "size": 1.0}\n', "", "size is not an integer"),
        (b'{"path": "s3://b/k", "size": 1}\n{"path": "s3://c/k", "size": 1}\n', "", "bucket"),
        (b'{"path": "s3://b/k", "size": 1}', "", "not terminated"),
        (b'{"path": "s3://b/k", "size": 1}\n\n', "", "empty"),
        (b'{"path": "s3://b/", "size": 1}\n', "", "empty key"),
        (b'{"path": "s3://b", "size": 1}\n', "", "no bucket and key"),
        (b'{"path": "gs://b/k", "size": 1}\n', "", "not an s3://"),
        (b'{"path": "s3://b/k", "size": 1, "num_rows": null}\n', "", "exactly"),
        (b'{"path": "s3://b/k", "path": "s3://b/j", "size": 1}\n', "", "twice"),
        (b'["s3://b/k", 1]\n', "", "exactly"),
        (b'{"path": "s3://b/a\\tb", "size": 1}\n', "", "TAB"),
        (b'{"path": "s3://b/\\ud800", "size": 1}\n', "", "UTF-8"),
        (b'{"path": "s3://b/q/k", "size": 1}\n', "p/", "outside the requested prefix"),
        (b'{"path": "s3://b/p/k", "size": 1}\n', "p", "end with '/'"),
    ],
)
def test_daft_refuses_what_it_cannot_represent(payload: bytes, prefix: str, reason: str) -> None:
    """Normalising and counting refuse the same products, for the same reason.

    The normaliser streams, so rows before the refused line may already be on
    stdout; the harness discards the output of a normaliser that exits nonzero
    (``adapters.normalize_to_path`` raises)."""
    done = run("daft", "glob-jsonl", prefix, payload)
    assert done.returncode != 0
    assert b"ContractViolation" in done.stderr
    assert reason.encode() in done.stderr
    with pytest.raises(ValueError, match=reason):
        load_adapter(REPO, "daft").count_rows(payload, "glob-jsonl", prefix=prefix)


def test_daft_keeps_duplicates_and_a_key_equal_to_its_prefix() -> None:
    """Rows are not added or removed: a duplicate path stays visible, and an
    object whose key is exactly the prefix (a nonzero ``p/``) is a row."""
    payload = (
        b'{"path": "s3://b/p/", "size": 3}\n'
        b'{"path": "s3://b/p/k", "size": 1}\n'
        b'{"path": "s3://b/p/k", "size": 1}\n'
    )
    done = run("daft", "glob-jsonl", "p/", payload)
    assert done.returncode == 0, done.stderr
    assert done.stdout == b"p/\t3\t-\t-\t-\np/k\t1\t-\t-\t-\np/k\t1\t-\t-\t-\n"
    assert load_adapter(REPO, "daft").count_rows(payload, "glob-jsonl", prefix="p/") == 3


DAFT_OPTION_PREFIXES = [
    "-a/",
    "-1/",
    "-/",
    "--help/",
    "-h/",
    "--input/",
    "--config=x/",
    "--/",
    "--prefix=x/",
    "=/",
]


@pytest.mark.parametrize("prefix", DAFT_OPTION_PREFIXES)
def test_daft_normalizer_reads_an_option_shaped_prefix_as_the_prefix(
    prefix: str, tmp_path: Path
) -> None:
    """The harness passes ``MODE PREFIX`` first; a prefix is never an option, and
    the harness's normalise and count entry points agree on it."""
    payload = json.dumps({"path": f"s3://b/{prefix}k", "size": 1}).encode() + b"\n"
    done = run("daft", "glob-jsonl", prefix, payload)
    assert done.returncode == 0, done.stderr
    assert done.stdout == f"{prefix}k\t1\t-\t-\t-\n".encode()
    product = tmp_path / "listing.jsonl"
    product.write_bytes(payload)
    out = tmp_path / "normalized.txt"
    adapter_dir = REPO / "tools/daft/adapter"
    harness_adapters.normalize_to_path(
        adapter_dir, "daft", "glob-jsonl", prefix, out, input_path=product
    )
    assert out.read_bytes() == done.stdout
    assert (
        harness_adapters.count_rows(adapter_dir, "daft", "glob-jsonl", prefix, product, tmp_path)
        == 1
    )


@pytest.mark.parametrize("prefix", DAFT_OPTION_PREFIXES)
def test_daft_launcher_reads_an_option_shaped_prefix_as_the_prefix(
    prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The adapter renders ``--prefix=VALUE``; the launcher's parser keeps the value."""
    launcher = _daft_launcher(monkeypatch)
    args = launcher._parser().parse_args(
        ["--bucket=b", "--region=r", f"--prefix={prefix}", "--output=/o", "--max-connections", "8"]
    )
    assert args.prefix == prefix
    assert launcher._refusal(args) is None
    assert (
        launcher._spelling_refusal(
            ["--bucket=b", "--region=r", f"--prefix={prefix}", "--output=/o"], args
        )
        is None
    )


def _daft_launcher(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """Load the launcher without leaving bytecode in ``build/``: every file there
    is a build input, so a stray ``__pycache__`` would move ``tool_build_sha256``."""
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    path = REPO / "tools/daft/build/daft_list.py"
    spec = importlib.util.spec_from_file_location("_daft_launcher", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert not (path.parent / "__pycache__").exists()
    return module


@pytest.mark.parametrize(
    ("path", "bucket", "prefix", "inside"),
    [
        ("s3://b/k", "b", "", True),
        ("s3://b//lead", "b", "", True),
        ("s3://b/p/", "b", "p/", True),
        ("s3://b/p/k", "b", "p/", True),
        ("s3://bb/k", "b", "", False),
        ("s3://c/k", "b", "", False),
        ("s3://b/", "b", "", False),
        ("s3://b/q/k", "b", "p/", False),
        (None, "b", "", False),
    ],
)
def test_daft_launcher_refuses_a_row_outside_the_requested_bucket(
    path: object, bucket: str, prefix: str, inside: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The check the normaliser cannot make, since it is never handed the bucket."""
    assert _daft_launcher(monkeypatch).in_scope(path, bucket, prefix) is inside


@pytest.mark.parametrize(
    "argv",
    [
        ["--bucket=b", "--region=r", "--prefix=p", "--output=/o", "--max-connections", "8"],
        ["--bucket=b", "--region=r", "--prefix=p*/", "--output=/o", "--max-connections", "8"],
        ["--bucket=b/c", "--region=r", "--prefix=", "--output=/o", "--max-connections", "8"],
        ["--bucket=b", "--region=r", "--prefix=", "--output=/o", "--max-connections", "0"],
        ["--bucket=b", "--region=r", "--prefix=", "--output=/o", "--max-connections", str(2**32)],
        # A string value not spelled --name=VALUE, or given twice, is refused.
        ["--bucket=b", "--region=r", "--prefix", "x/", "--output=/o", "--max-connections", "8"],
        # A bare spelling beside an = spelling: argparse would keep the last.
        [
            "--bucket=b",
            "--region=r",
            "--prefix",
            "p/",
            "--prefix=",
            "--output=/o",
            "--max-connections",
            "8",
        ],
        [
            "--bucket=b",
            "--region=r",
            "--prefix=",
            "--prefix",
            "p/",
            "--output=/o",
            "--max-connections",
            "8",
        ],
        # Prefixes Daft's glob would rewrite by dropping empty fragments.
        ["--bucket=b", "--region=r", "--prefix=/a/", "--output=/o", "--max-connections", "8"],
        ["--bucket=b", "--region=r", "--prefix=a//b/", "--output=/o", "--max-connections", "8"],
        ["--bucket=b", "--region=r", "--prefix=/", "--output=/o", "--max-connections", "8"],
        [
            "--bucket=b",
            "--region=r",
            "--prefix=a/",
            "--prefix=b/",
            "--output=/o",
            "--max-connections",
            "8",
        ],
    ],
)
def test_daft_launcher_refuses_a_request_before_importing_daft(
    argv: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exit 2 without importing Daft, which is not installed in this environment."""
    assert _daft_launcher(monkeypatch).main(argv) == 2


def test_daft_observed_product_normalises_to_the_bucket_less_the_filtered_objects() -> None:
    """The real v0.7.26 product from the emulator observation, through the
    harness's normaliser: the 337 keys written less the ten the glob filter names."""
    observed = REPO / "tools/daft/receipts/observations-v0.7.26/adapter-modes"
    record = json.loads((observed / "summary.json").read_text())
    payload = (observed / "awkward-listing.jsonl").read_bytes()
    outputs = record["awkward"]["raw_outputs"]
    assert hashlib.sha256(payload).hexdigest() == outputs["native/listing.jsonl"]["sha256"]
    keys = record["daft_awkward_keys"]
    done = run("daft", "glob-jsonl", "", payload)
    assert done.returncode == 0, done.stderr
    assert hashlib.sha256(done.stdout).hexdigest() == outputs["normalized.txt"]["sha256"]
    records = list(read_records(io.BytesIO(done.stdout)))
    emitted = {record.key: int(record.size or "-1") for record in records}
    filtered = {
        "_SUCCESS",
        "dir-with-marker/",
        "marker/",
        "spark/.part-00000.parquet.crc",
        "spark/Part-00001.CRC",
        "spark/_COMMITTED_456",
        "spark/_Common_Metadata",
        "spark/_SUCCESS",
        "spark/_metadata",
        "spark/_started_123",
    }
    assert len(keys) == 337
    assert emitted == {
        row["key"].encode(): row["size"] for row in keys if row["key"] not in filtered
    }


@pytest.mark.parametrize(
    "prefix",
    ["", "a/", "-a/", "--/", "=/", "/", "/a/", "a//b/", "a/b//", "//", "p", "p*/", "p[0]/", "q\\/"],
)
def test_daft_adapter_and_launcher_agree_on_every_prefix(
    prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One rule in two places: what the adapter compiles, the launcher accepts."""
    from benchmark.runtime.command_adapter import (
        CommandAdapterError,
        CommandRequest,
        load_command_adapter,
    )

    adapter = load_command_adapter(REPO / "tools/daft/adapter/command.py")
    try:
        adapter.compile(
            CommandRequest("glob-jsonl", "b", "r", prefix, tool="daft", sink_dir="/sink")
        )
        compiled = True
    except CommandAdapterError:
        compiled = False
    assert compiled == (_daft_launcher(monkeypatch).prefix_refusal(prefix) is None)


# ── obstore: the launcher's JSON lines ───────────────────────────────────────


def _obstore_line(**members: object) -> bytes:
    row: dict[str, object] = {
        "path": "a/b",
        "size": 3,
        "e_tag": '"abc"',
        "last_modified": "2026-01-01T00:00:00+00:00",
    }
    row.update(members)
    return (json.dumps(row, ensure_ascii=True) + "\n").encode()


def test_obstore_field_rules_null_etag_quotes_fraction_and_utf8_keys() -> None:
    payload = (
        _obstore_line()
        + _obstore_line(path="café/\U0001f600", e_tag=None)
        + _obstore_line(last_modified="2026-01-01T00:00:59.999999+00:00", e_tag="bare")
    )
    done = run("obstore", "stream-jsonl", "", payload)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [
        b"a/b\t3\tabc\t2026-01-01T00:00:00Z\t-",
        "café/\U0001f600\t3\t-\t2026-01-01T00:00:00Z\t-".encode(),
        # Truncated, never rounded, to the second.
        b"a/b\t3\tbare\t2026-01-01T00:00:59Z\t-",
    ]
    assert load_adapter(REPO, "obstore").count_rows(payload, "stream-jsonl") == 3


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(b"\n", id="blank-line"),
        pytest.param(_obstore_line().rstrip(b"\n"), id="truncated-final-line"),
        pytest.param(_obstore_line() + b"\n" + _obstore_line(), id="blank-line-between"),
        pytest.param(b"[1]\n", id="not-an-object"),
        pytest.param(_obstore_line(version=None), id="extra-member"),
        pytest.param(_obstore_line(size=-1), id="negative-size"),
        pytest.param(_obstore_line(size=True), id="boolean-size"),
        pytest.param(_obstore_line(last_modified="2026-01-01T00:00:00+01:00"), id="non-utc"),
        pytest.param(_obstore_line(last_modified="2026-01-01T00:00:00"), id="naive-time"),
        pytest.param(_obstore_line(path=""), id="empty-key-of-a-listed-slash"),
        pytest.param(_obstore_line(path="a\tb"), id="tab-in-key"),
        pytest.param(_obstore_line(path="a\ud800"), id="lone-surrogate"),
        pytest.param(_obstore_line(e_tag='"a"b"'), id="inner-quote-in-etag"),
        pytest.param(
            _obstore_line().replace(b'{"path": "a/b"', b'{"path": "x", "path": "a/b"'),
            id="repeated-member",
        ),
    ],
)
def test_obstore_count_and_normalize_refuse_the_same_products(payload: bytes) -> None:
    """One reader for both paths: a product the normaliser refuses is never counted."""
    done = run("obstore", "stream-jsonl", "", payload)
    assert done.returncode != 0
    with pytest.raises((ValueError, ContractViolation)):
        load_adapter(REPO, "obstore").count_rows(payload, "stream-jsonl")


@pytest.mark.parametrize("prefix", ["-1/", "--config=x/", "--input", "-h"])
def test_obstore_an_option_shaped_prefix_counts_and_normalizes_alike_through_the_harness(
    tmp_path: Path, prefix: str
) -> None:
    """The harness passes the literal prefix before its options; the normaliser
    reads it as the prefix, so the worker's count and the verifier's rows agree."""
    from benchmark import adapters

    product = tmp_path / "listing.jsonl"
    product.write_bytes(_obstore_line(path="-1/a") + _obstore_line(path="-1/b"))
    out = tmp_path / "normalized.txt"
    adapter_dir = REPO / "tools/obstore/adapter"
    adapters.normalize_to_path(
        adapter_dir, "obstore", "stream-jsonl", prefix, out, input_path=product
    )
    counted = adapters.count_rows(adapter_dir, "obstore", "stream-jsonl", prefix, product, tmp_path)
    assert counted == len(out.read_bytes().splitlines()) == 2


# ── datachain: the 0.63.4 launcher and catalog, rebuilt from the observations' records ──


def _datachain_build_catalog(
    directory: Path,
    catalog: dict[str, Any],
    objects: list[tuple[str, int]],
    source: str,
) -> Path:
    """A catalog in the shape DataChain 0.63.4 wrote: the recorded DDL, the
    recorded dataset, version, project and namespace rows, and one listing row
    per object, as the observed catalogs store them."""
    import sqlite3

    directory.mkdir(parents=True)
    ddl = DATACHAIN_RECORD["runs"]["read-storage-snapshot"]["catalog"]["catalog_ddl"]
    connection = sqlite3.connect(directory / "db")
    try:
        for statement in [*ddl, catalog["table_ddl"]]:
            connection.execute(statement)
        for table in ("namespaces", "projects", "datasets", "datasets_versions"):
            for row in catalog[table]:
                columns = ", ".join(row)
                marks = ", ".join("?" for _ in row)
                connection.execute(
                    f"INSERT INTO {table} ({columns}) VALUES ({marks})", list(row.values())
                )
        connection.executemany(
            f'INSERT INTO "{catalog["table"]}" (sys__id, file__source, file__path, file__size, '
            "file__version, file__etag, file__is_latest, file__last_modified, file__location, "
            "file__md5, file__is_deleted) VALUES (?, ?, ?, ?, '', ?, 1, ?, NULL, '', 0)",
            [
                (number, source, key, size, datachain_etag(key), DATACHAIN_STORED_TIME)
                for number, (key, size) in enumerate(objects, start=1)
            ],
        )
        connection.commit()
    finally:
        connection.close()
    return directory


def _datachain_run_objects(run_name: str) -> tuple[list[tuple[str, int]], str]:
    run = DATACHAIN_RECORD["runs"][run_name]
    if run["bucket"] == DATACHAIN_RECORD["buckets"]["unframeable"]:
        # The three keys the launcher printed (the record keeps that stream).
        keys = [
            datachain_unescape(line.split("\t")[0])
            for line in DATACHAIN_RECORD["runs"]["list-storage-tsv-unframeable"][
                "stdout_product_text"
            ].splitlines()
        ]
        return [(key, 1) for key in keys], f"s3://{run['bucket']}"
    objects = [(key, size) for key, size in DATACHAIN_OBJECTS if key.startswith(run["prefix"])]
    return objects, f"s3://{run['bucket']}"


def datachain_unescape(escaped: str) -> str:
    table = {"\\": "\\", "t": "\t", "n": "\n", "r": "\r"}
    return re.sub(r"\\(.)", lambda match: table[match.group(1)], escaped)


def _datachain_catalog(tmp_path: Path, run_name: str = "read-storage-snapshot") -> Path:
    """A writable catalog directory rebuilt from one snapshot run's record."""
    objects, source = _datachain_run_objects(run_name)
    catalog = DATACHAIN_RECORD["runs"][run_name]["catalog"]
    assert catalog["table_rows"] == len(objects)
    return _datachain_build_catalog(tmp_path / "datachain", catalog, objects, source)


def _datachain_snapshot(catalog: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(adapter_path("datachain")), "read-storage-snapshot", "", "--dataset", str(catalog)],
        capture_output=True,
        check=False,
    )


def test_datachain_snapshot_round_trips_to_the_stream(tmp_path: Path) -> None:
    """DataChain's own catalog, read back after the subject, is the listing the
    stream mode printed for the same bucket: same rows, same fields."""
    catalog = _datachain_catalog(tmp_path)
    done = _datachain_snapshot(catalog)
    assert done.returncode == 0, done.stderr
    stream = run(
        "datachain", "list-storage-tsv", "", FIXTURES[("datachain", "list-storage-tsv")][0]
    )
    assert done.stdout == stream.stdout
    assert [r.key for r in read_records(io.BytesIO(done.stdout))] == DATACHAIN_KEYS
    assert len(DATACHAIN_KEYS) == DATACHAIN_RECORD["runs"]["read-storage-snapshot"]["count_rows"]
    adapter = load_adapter(REPO, "datachain")
    assert adapter.count_rows(b"", "read-storage-snapshot", "", str(tmp_path)) == len(
        DATACHAIN_KEYS
    )


def _sql(catalog: Path, statement: str) -> None:
    import sqlite3

    connection = sqlite3.connect(catalog / "db")
    try:
        # Changes land in the database file itself, where an immutable reader looks.
        connection.execute("PRAGMA journal_mode=DELETE")
        connection.execute(statement)
        connection.commit()
    finally:
        connection.close()


_TABLE = '"src_system_listing_lst__current__s3://datachain-adapter-fixture/_1_0_0"'


@pytest.mark.parametrize(
    ("statement", "message"),
    [
        ("UPDATE datasets_versions SET status = 2", b"status 2"),
        ("UPDATE datasets_versions SET num_objects = num_objects + 1", b"its version says"),
        (f"UPDATE {_TABLE} SET file__is_latest = 0 WHERE sys__id = 3", b"not a current"),
        (f"UPDATE {_TABLE} SET file__version = 'v1' WHERE sys__id = 3", b"not a current"),
        (
            f"UPDATE {_TABLE} SET file__last_modified = '2026-12-16 18:46:38+01:00' "
            "WHERE sys__id = 3",
            b"is not UTC text",
        ),
        (f"UPDATE {_TABLE} SET file__etag = NULL WHERE sys__id = 3", b"has no text etag"),
        (
            f"UPDATE {_TABLE} SET file__source = 's3://another-bucket' WHERE sys__id = 3",
            b"names source",
        ),
        (f"UPDATE {_TABLE} SET file__path = 'a\tb' WHERE sys__id = 3", b"cannot carry"),
        ("UPDATE datasets SET name = 'lst__s3://datachain-adapter-fixture/'", b"current-object"),
        (f"DROP TABLE {_TABLE}", b"is absent"),
        (
            "INSERT INTO datasets_versions (id, uuid, dataset_id, version, status, "
            "feature_schema, created_at, num_objects, size, preview, sources, query_script, "
            "schema, error_message, error_stack, script_output, pending_metadata_drop) SELECT 2, "
            "'u2', dataset_id, '1.0.1', status, feature_schema, created_at, num_objects, size, "
            "preview, sources, query_script, schema, error_message, error_stack, script_output, "
            "pending_metadata_drop "
            "FROM datasets_versions",
            b"2 snapshot versions",
        ),
    ],
)
def test_datachain_refuses_a_catalog_that_is_not_one_complete_current_snapshot(
    tmp_path: Path, statement: str, message: bytes
) -> None:
    catalog = _datachain_catalog(tmp_path)
    _sql(catalog, statement)
    done = _datachain_snapshot(catalog)
    assert done.returncode != 0
    assert message in done.stderr, done.stderr
    with pytest.raises(Exception):  # noqa: B017 - the worker records any refusal
        load_adapter(REPO, "datachain").count_rows(b"", "read-storage-snapshot", "", str(tmp_path))


def test_datachain_refuses_a_catalog_with_an_unapplied_log(tmp_path: Path) -> None:
    catalog = _datachain_catalog(tmp_path)
    (catalog / "db-wal").write_bytes(b"x")
    done = _datachain_snapshot(catalog)
    assert done.returncode != 0
    assert b"unapplied db-wal" in done.stderr


def test_datachain_refuses_a_directory_without_a_catalog(tmp_path: Path) -> None:
    (tmp_path / "datachain").mkdir()
    done = _datachain_snapshot(tmp_path / "datachain")
    assert done.returncode != 0
    assert b"holds no DataChain catalog" in done.stderr


def test_datachain_stream_unescapes_keys_and_cuts_times_to_seconds() -> None:
    payload = (
        b"back\\\\slash\t1\tabc\t2026-12-16T18:46:38.987654+00:00\n"
        b"plain\t0\td41d8cd98f00b204e9800998ecf8427e\t2026-12-16T18:46:38+00:00\n"
    )
    done = run("datachain", "list-storage-tsv", "", payload)
    assert done.returncode == 0, done.stderr
    assert done.stdout == (
        b"back\\slash\t1\tabc\t2026-12-16T18:46:38Z\t-\n"
        b"plain\t0\td41d8cd98f00b204e9800998ecf8427e\t2026-12-16T18:46:38Z\t-\n"
    )


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (b"k\t1\te\n", b"3 fields"),
        (b"k\t1\te\t2026-12-16T18:46:38+00:00\textra\n", b"5 fields"),
        (b"k\\x\t1\te\t2026-12-16T18:46:38+00:00\n", b"unknown or trailing escape"),
        (b"k\\\t1\te\t2026-12-16T18:46:38+00:00\n", b"unknown or trailing escape"),
        (b"k\t1\te\t2026-12-16T18:46:38\n", b"is not UTC"),
        (b"k\t1\te\t2026-12-16T18:46:38+01:00\n", b"is not UTC"),
        (b"k\t1\te\tyesterday\n", b"not ISO 8601"),
        (b"k\t-1\te\t2026-12-16T18:46:38+00:00\n", b"size must be decimal digits"),
        (b'k\t1\t"e"\t2026-12-16T18:46:38+00:00\n', b"UNQUOTED"),
        (b"tab\\there\t1\te\t2026-12-16T18:46:38+00:00\n", b"cannot carry"),
        (b"k\t1\te\t2026-12-16T18:46:38+00:00", b"not terminated"),
    ],
)
def test_datachain_stream_refuses_what_the_launcher_does_not_write(
    payload: bytes, message: bytes
) -> None:
    done = run("datachain", "list-storage-tsv", "", payload)
    assert done.returncode != 0
    assert message in done.stderr, done.stderr
    with pytest.raises(Exception):  # noqa: B017 - the worker records any refusal
        load_adapter(REPO, "datachain").count_rows(payload, "list-storage-tsv")


@pytest.mark.parametrize(
    "run_name", ["list-storage-tsv-unframeable", "read-storage-snapshot-unframeable"]
)
def test_datachain_an_unframeable_key_is_a_count_error_not_rows(
    tmp_path: Path, run_name: str
) -> None:
    """The observed TAB and LF keys: the subject exited 0 with a usable product,
    and the worker's count must fail (recorded as ``row_count_error``, settling as
    a postprocessing failure) rather than count or emit anything."""
    native = tmp_path / "native"
    mode = run_name.removesuffix("-unframeable")
    if mode == "list-storage-tsv":
        native.mkdir()
        stdout = native / "listing.tsv"
        stdout.write_text(DATACHAIN_RECORD["runs"][run_name]["stdout_product_text"])
    else:
        _datachain_catalog(native, run_name)
        stdout = tmp_path / "stdout.log"
        stdout.touch()
    with pytest.raises(AdapterError, match="cannot carry"):
        harness_adapters.count_rows(
            REPO / "tools/datachain/adapter", "datachain", mode, "", stdout, native
        )


DATACHAIN_OPTION_RECORD = json.loads(
    (DATACHAIN_RECORDS / "option-prefixes/summary.json").read_text()
)
DATACHAIN_OPTION_RUNS = {
    (run["mode"], run["prefix"]): run for run in DATACHAIN_OPTION_RECORD["runs"]
}


@pytest.mark.parametrize(
    "prefix", ["-a/", "--help/", "-1/", "--config=x/", "--/", "-/", "=/", "x{a}]/", "x{}/"]
)
def test_datachain_literal_prefixes_through_the_harness_invocation(
    tmp_path: Path, prefix: str
) -> None:
    """Prefixes shaped like options or holding brackets and braces DataChain lists
    literally: every observed request carried the prefix, and the harness's
    normalise and count paths read the keys it listed with that prefix and agree."""
    stream = DATACHAIN_OPTION_RUNS[("list-storage-tsv", prefix)]
    assert stream["request_prefixes"] == [prefix]
    product = tmp_path / "listing.tsv"
    product.write_bytes(datachain_stream([(key, 1) for key in stream["normalized_keys"]]))
    normalized = tmp_path / "normalized.txt"
    harness_adapters.normalize_to_path(
        REPO / "tools/datachain/adapter",
        "datachain",
        "list-storage-tsv",
        prefix,
        normalized,
        input_path=product,
    )
    keys = [parse_line(line).key for line in normalized.read_bytes().splitlines()]
    assert keys and all(key.startswith(prefix.encode()) for key in keys)
    assert keys == [key.encode() for key in stream["expected_keys"]]
    count = harness_adapters.count_rows(
        REPO / "tools/datachain/adapter", "datachain", "list-storage-tsv", prefix, product, tmp_path
    )
    assert count == len(keys)


@pytest.mark.parametrize("prefix", ["-a/", "--help/", "x{a}]/"])
def test_datachain_a_scoped_catalog_answers_only_for_its_own_prefix(
    tmp_path: Path, prefix: str
) -> None:
    run = DATACHAIN_OPTION_RUNS[("read-storage-snapshot", prefix)]
    native = tmp_path / "native"
    _datachain_build_catalog(
        native / "datachain",
        run["catalog"],
        [(key, 1) for key in run["expected_keys"]],
        f"s3://{DATACHAIN_OPTION_RECORD['bucket']}",
    )
    stdout = tmp_path / "stdout.txt"
    stdout.touch()
    adapter_dir = REPO / "tools/datachain/adapter"
    count = harness_adapters.count_rows(
        adapter_dir, "datachain", "read-storage-snapshot", prefix, stdout, native
    )
    assert count == len(run["expected_keys"])
    normalized = tmp_path / "normalized.txt"
    harness_adapters.normalize_to_path(
        adapter_dir,
        "datachain",
        "read-storage-snapshot",
        prefix,
        normalized,
        dataset=native / "datachain",
    )
    assert [parse_line(line).key for line in normalized.read_bytes().splitlines()] == [
        key.encode() for key in run["normalized_keys"]
    ]
    for other in ("", "-a", "plain/", "-a/x/"):
        with pytest.raises(AdapterError, match="not the requested prefix"):
            harness_adapters.count_rows(
                adapter_dir, "datachain", "read-storage-snapshot", other, stdout, native
            )


def test_datachain_a_whole_bucket_catalog_is_refused_for_a_prefix(tmp_path: Path) -> None:
    catalog = _datachain_catalog(tmp_path)
    done = subprocess.run(
        [
            str(adapter_path("datachain")),
            "read-storage-snapshot",
            "data/d01/",
            "--dataset",
            str(catalog),
        ],
        capture_output=True,
        check=False,
    )
    assert done.returncode != 0
    assert b"not the requested prefix 'data/d01/'" in done.stderr
    scoped = _datachain_catalog(tmp_path / "scoped", "read-storage-snapshot-prefix")
    done = subprocess.run(
        [
            str(adapter_path("datachain")),
            "read-storage-snapshot",
            "data/d01/",
            "--dataset",
            str(scoped),
        ],
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == 30


def test_datachain_a_stream_row_outside_the_prefix_is_refused() -> None:
    payload = b"a/k\t1\te\t2026-12-16T18:46:38+00:00\nb/k\t1\te\t2026-12-16T18:46:38+00:00\n"
    done = run("datachain", "list-storage-tsv", "a/", payload)
    assert done.returncode != 0
    assert b"outside the requested prefix" in done.stderr
    with pytest.raises(Exception):  # noqa: B017 - the worker records any refusal
        load_adapter(REPO, "datachain").count_rows(payload, "list-storage-tsv", "a/")


@pytest.mark.parametrize("directory", ["A%20B", "a?b", "c#d", "e%3Fdb"])
def test_datachain_reads_a_catalog_wherever_its_directory_is_named(
    tmp_path: Path, directory: str
) -> None:
    """The catalog path is percent-encoded into its SQLite URI: a `%`, `?` or `#`
    in a directory name names that directory, never a sibling."""
    target = _datachain_catalog(tmp_path / directory)
    # A decoy where a mis-decoded `A%20B` would look.
    _datachain_catalog(tmp_path / "A B", "read-storage-snapshot-prefix")
    done = _datachain_snapshot(target)
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == len(DATACHAIN_KEYS)


def test_datachain_an_empty_etag_is_unexposed_in_both_products(tmp_path: Path) -> None:
    payload = b"k\t1\t\t2026-12-16T18:46:38+00:00\n"
    done = run("datachain", "list-storage-tsv", "", payload)
    assert done.returncode == 0, done.stderr
    assert done.stdout == b"k\t1\t-\t2026-12-16T18:46:38Z\t-\n"
    catalog = _datachain_catalog(tmp_path)
    _sql(catalog, f"UPDATE {_TABLE} SET file__etag = '' WHERE sys__id = 3")
    done = _datachain_snapshot(catalog)
    assert done.returncode == 0, done.stderr
    third = done.stdout.splitlines()[2].split(b"\t")
    assert third[2] == b"-"


@pytest.mark.parametrize(
    ("stream", "stored", "expected"),
    [
        ("0001-01-01T00:00:00+00:00", "0001-01-01 00:00:00", b"0001-01-01T00:00:00Z"),
        ("0987-06-05T04:03:02.5+00:00", "0987-06-05 04:03:02.500000", b"0987-06-05T04:03:02Z"),
    ],
)
def test_datachain_years_before_1000_keep_four_digits_in_both_products(
    tmp_path: Path, stream: str, stored: str, expected: bytes
) -> None:
    done = run("datachain", "list-storage-tsv", "", f"k\t1\te\t{stream}\n".encode())
    assert done.returncode == 0, done.stderr
    assert done.stdout.split(b"\t")[3] == expected
    catalog = _datachain_catalog(tmp_path)
    _sql(catalog, f"UPDATE {_TABLE} SET file__last_modified = '{stored}' WHERE sys__id = 3")
    done = _datachain_snapshot(catalog)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[2].split(b"\t")[3] == expected


def test_datachain_a_snapshot_row_outside_its_prefix_is_refused(tmp_path: Path) -> None:
    scoped = _datachain_catalog(tmp_path, "read-storage-snapshot-prefix")
    table = '"src_system_listing_lst__current__s3://datachain-adapter-fixture/data/d01/_1_0_0"'
    _sql(scoped, f"UPDATE {table} SET file__path = 'data/d02/x' WHERE sys__id = 3")
    done = subprocess.run(
        [
            str(adapter_path("datachain")),
            "read-storage-snapshot",
            "data/d01/",
            "--dataset",
            str(scoped),
        ],
        capture_output=True,
        check=False,
    )
    assert done.returncode != 0
    assert b"outside the requested prefix" in done.stderr


def test_datachain_normalizer_takes_options_when_the_prefix_is_left_out(tmp_path: Path) -> None:
    catalog = _datachain_catalog(tmp_path)
    done = subprocess.run(
        [str(adapter_path("datachain")), "read-storage-snapshot", "--dataset", str(catalog)],
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == len(DATACHAIN_KEYS)


# ── disky: the 1e0b516 capsule, on listings in its shard schema ──────────

# Keys of the shapes the local observations listed: awkward spellings, folder
# markers, option-shaped prefixes, keys that are prefixes of other keys, and
# the one-character keys a whole-bucket split can start at.
DISKY_KEYS = sorted(
    key.encode()
    for key in (
        "  leading and trailing  ",
        "-",
        "--help/y.bin",
        "-a/x.bin",
        "/leading-slash",
        "a/b/c/d/e/f/g/h/deep.txt",
        "back\\slash\\key",
        "ctrl\x01byte",
        "data/d00/f0000.bin",
        "data/d00/f0001.bin",
        "data/d05",
        "data/d05/f0000.bin",
        "del\x7fbyte",
        "double//slash//key",
        "empty-object",
        "f",
        "folder/",
        "folder/inside.txt",
        "glacier-object",
        "hash#key",
        "i",
        "ia-object",
        "marker/",
        "multipart-object",
        "o",
        "percent%20and+plus&amp",
        "question?key",
        "quote\"and'apostrophe",
        "space in name.txt",
        "unicode/café/日本語/\U0001f600.txt",
    )
)
WHOLE_RANGES = (("", "f"), ("f", "i"), ("i", "o"), ("o", "x"), ("x", None))
"""The ranges a whole-bucket adaptive run of the observed bucket recorded."""


def _disky_listing_row(key: bytes) -> tuple[Any, ...]:
    return ("b", key.decode(), len(key), "2026-12-16 10:11:12+00", 1, None, '"e0"')


def _write_disky_shards(
    native: Path, shards: dict[str, list[tuple[Any, ...]]], marker: dict[str, Any] | None
) -> None:
    """Shards in disky's schema and, unless ``marker`` is None, its success marker."""
    import duckdb

    listing = native / "listing"
    listing.mkdir(parents=True)
    with duckdb.connect() as connection:
        for name, rows in shards.items():
            connection.execute(
                "CREATE OR REPLACE TABLE t (bucket VARCHAR, name VARCHAR, size_bytes BIGINT, "
                "created TIMESTAMPTZ, storage_class_id BIGINT, generation BIGINT, version VARCHAR)"
            )
            if rows:
                connection.executemany("INSERT INTO t VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
            connection.execute("COPY t TO ? (FORMAT PARQUET)", [str(listing / name)])
    if marker is not None:
        document = {
            "bucket": "b",
            "prefix": None,
            "mode": "adaptive",
            "started": "2026-12-16T00:00:00+00:00",
            "finished": "2026-12-16T00:00:01+00:00",
            **marker,
        }
        (listing / "_SUCCESS.json").write_text(json.dumps(document))


def _disky_product(
    tmp_path: Path, kind: str = "adaptive", prefix: str = "", finished: bool = True
) -> Path:
    """A listing like one a run of ``kind`` writes: ``adaptive`` splits the whole
    bucket at the observed keys over two processes' shards, ``serial`` is one
    range in one shard, and a prefix gives its one seed range."""
    native = tmp_path / "native"
    keys = [key for key in DISKY_KEYS if key.startswith(prefix.encode())]
    if prefix:
        bounds: tuple[tuple[str, str | None], ...] = ((prefix, prefix[:-1] + "0"),)
    elif kind == "serial":
        bounds = (("", None),)
    else:
        bounds = WHOLE_RANGES
    ranges = [
        [
            start,
            end,
            sum(1 for k in keys if k.decode() >= start and (end is None or k.decode() < end)),
        ]
        for start, end in bounds
    ]
    rows = [_disky_listing_row(key) for key in keys]
    if kind == "adaptive" and not prefix:
        shards = {
            "shard-00-0000.parquet": [row for row in rows if row[1] < "f"],
            "shard-01-0000.parquet": [row for row in rows if row[1] >= "f"],
        }
    else:
        shards = {"shard-00-0000.parquet": rows}
    marker = {"objects": len(rows), "ranges": ranges, "prefix": prefix or None}
    _write_disky_shards(native, shards, marker if finished else None)
    return native


def _disky(
    native: Path, mode: str = "adaptive", prefix: str = ""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [str(adapter_path("disky")), mode, prefix, "--dataset", str(native / "listing")],
        capture_output=True,
        check=False,
    )


def _disky_marker(native: Path, change: Callable[[dict[str, Any]], None]) -> None:
    _rewrite_json(native / "listing" / "_SUCCESS.json", change)


@pytest.mark.parametrize("mode", ["adaptive", "serial"])
def test_disky_round_trips_a_listing(tmp_path: Path, mode: str) -> None:
    """Both entry points read every shard to the keys, in key-byte order."""
    native = _disky_product(tmp_path, mode)
    done = _disky(native, mode)
    assert done.returncode == 0, done.stderr
    assert done.stdout == b"".join(
        key + b"\t%d\te0\t2026-12-16T10:11:12Z\t-\n" % len(key) for key in DISKY_KEYS
    )
    adapter = load_adapter(REPO, "disky")
    assert adapter.count_rows(b"", mode, native_root=str(native)) == len(DISKY_KEYS)


def _write_disky_listing(native: Path, rows: list[tuple[Any, ...]], **marker: Any) -> None:
    """A one-shard listing in disky's schema, and its marker, built from scratch."""
    _write_disky_shards(
        native,
        {"shard-00-0000.parquet": rows},
        {"objects": len(rows), "ranges": [["", None, len(rows)]], **marker},
    )


def _disky_row(
    key: str, etag: str | None = '"e"', generation: int | None = None
) -> tuple[Any, ...]:
    return ("b", key, 1, "2026-12-16 10:11:12.987654+00", 1, generation, etag)


def test_disky_an_empty_listing_normalises_to_nothing(tmp_path: Path) -> None:
    native = tmp_path / "native"
    _write_disky_listing(native, [])
    done = _disky(native)
    assert done.returncode == 0, done.stderr
    assert done.stdout == b""
    assert load_adapter(REPO, "disky").count_rows(b"", "adaptive", native_root=str(native)) == 0


def test_disky_truncates_the_time_and_unquotes_the_etag(tmp_path: Path) -> None:
    native = tmp_path / "native"
    _write_disky_listing(native, [_disky_row("k")])
    done = _disky(native)
    assert done.returncode == 0, done.stderr
    assert done.stdout == b"k\t1\te\t2026-12-16T10:11:12Z\t-\n"


def _first_shard(native: Path, worker: str) -> Path:
    return next((native / "listing").glob(f"shard-{worker}-*.parquet"))


DISKY_REFUSALS: dict[str, tuple[Callable[[Path], object], bytes]] = {
    # A failed run, and one whose duplicate check fired, both leave shards only.
    "no-marker": (lambda n: (n / "listing/_SUCCESS.json").unlink(), b"no _SUCCESS.json"),
    "stray-file": (lambda n: (n / "listing/notes.txt").write_text("x"), b"unexpected entry"),
    "extra-member": (
        lambda n: _disky_marker(n, lambda m: m.__setitem__("x", 1)),
        b"members are",
    ),
    "planned-mode": (
        lambda n: _disky_marker(n, lambda m: m.__setitem__("mode", "planned")),
        b"mode is",
    ),
    "other-prefix": (
        lambda n: _disky_marker(n, lambda m: m.__setitem__("prefix", "data/")),
        b"lists prefix",
    ),
    "range-gap": (
        lambda n: _disky_marker(n, lambda m: m["ranges"][1].__setitem__(0, "g")),
        b"starts at",
    ),
    "range-short": (
        lambda n: _disky_marker(n, lambda m: m["ranges"][-1].__setitem__(1, "z")),
        b"ranges end at",
    ),
    "objects-miscounted": (
        lambda n: _disky_marker(n, lambda m: m.__setitem__("objects", m["objects"] + 1)),
        b"ranges hold",
    ),
    "shard-missing": (lambda n: _first_shard(n, "01").unlink(), b"keys; _SUCCESS.json records"),
    "shard-repeated": (
        lambda n: shutil.copy(_first_shard(n, "01"), n / "listing/shard-02-0000.parquet"),
        b"listed more than once",
    ),
}


@pytest.mark.parametrize("case", sorted(DISKY_REFUSALS))
def test_disky_refuses_a_listing_it_cannot_vouch_for(tmp_path: Path, case: str) -> None:
    """Both entry points refuse the same product for the same reason."""
    native = _disky_product(tmp_path)
    change, message = DISKY_REFUSALS[case]
    change(native)
    done = _disky(native)
    assert done.returncode == 1
    assert message in done.stderr
    with pytest.raises(ValueError, match=re.escape(message.decode())):
        load_adapter(REPO, "disky").count_rows(b"", "adaptive", native_root=str(native))


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([_disky_row("a\tb")], b"ContractViolation"),
        ([_disky_row("k", etag="e")], b"not one quoted value"),
        ([_disky_row("k", generation=7)], b"carries a generation"),
        ([("other", "k", 1, "2026-12-16 00:00:00+00", 1, None, '"e"')], b"names bucket"),
    ],
)
def test_disky_refuses_a_row_it_cannot_represent(
    tmp_path: Path, rows: list[tuple[Any, ...]], message: bytes
) -> None:
    native = tmp_path / "native"
    _write_disky_listing(native, rows)
    done = _disky(native)
    assert done.returncode == 1
    assert message in done.stderr


def test_disky_refuses_a_key_outside_the_requested_prefix(tmp_path: Path) -> None:
    native = tmp_path / "native"
    _write_disky_listing(
        native, [_disky_row("p/a"), _disky_row("q")], prefix="p/", ranges=[["p/", "p0", 2]]
    )
    done = _disky(native, prefix="p/")
    assert done.returncode == 1
    assert b"outside the prefix" in done.stderr


@pytest.mark.parametrize(("mode", "prefix"), [("adaptive", "-a/"), ("serial", "--help/")])
def test_disky_option_shaped_prefixes_count_and_normalise_alike(
    tmp_path: Path, mode: str, prefix: str
) -> None:
    """The harness's two entry points read a prefix spelled like an option literally."""
    from benchmark import adapters

    native = _disky_product(tmp_path, mode, prefix)
    adapter_dir = REPO / "tools/disky/adapter"
    out = tmp_path / "normalized.txt"
    adapters.normalize_to_path(adapter_dir, "disky", mode, prefix, out, dataset=native / "listing")
    keys = [record.key for record in read_records(io.BytesIO(out.read_bytes()))]
    assert keys == [key for key in DISKY_KEYS if key.startswith(prefix.encode())]
    assert len(keys) == 1
    stdout = tmp_path / "stdout.log"
    stdout.touch()
    assert adapters.count_rows(adapter_dir, "disky", mode, prefix, stdout, native) == len(keys)


def test_disky_a_failed_run_neither_counts_nor_normalises(tmp_path: Path) -> None:
    """What a run whose HEADs were refused leaves: shards, no marker."""
    native = _disky_product(tmp_path, finished=False)
    assert not (native / "listing/_SUCCESS.json").exists()
    assert list((native / "listing").glob("shard-*.parquet"))
    done = _disky(native)
    assert done.returncode == 1
    assert b"no _SUCCESS.json" in done.stderr
    with pytest.raises(ValueError, match=re.escape("no _SUCCESS.json")):
        load_adapter(REPO, "disky").count_rows(b"", "adaptive", native_root=str(native))


def _rename_key(native: Path, old: str, new: str) -> None:
    """Rewrite the shard holding ``old`` with ``new`` in its place, schema kept."""
    import duckdb

    for shard in (native / "listing").glob("shard-*.parquet"):
        staged = shard.with_suffix(".tmp")
        with duckdb.connect() as connection:
            hits = connection.execute(
                "SELECT count(*) FROM read_parquet(?) WHERE name = ?", [str(shard), old]
            ).fetchone()
            if not hits or not hits[0]:
                continue
            connection.execute(
                "COPY (SELECT bucket, CASE WHEN name = $old THEN $new ELSE name END AS name, "
                "size_bytes, created, storage_class_id, generation, version "
                "FROM read_parquet($src)) TO $dst (FORMAT PARQUET)",
                {"old": old, "new": new, "src": str(shard), "dst": str(staged)},
            )
        staged.replace(shard)


def test_disky_refuses_a_key_moved_between_ranges(tmp_path: Path) -> None:
    """Row totals can survive a substituted key; each range's own count cannot."""
    native = _disky_product(tmp_path)
    _rename_key(native, "f", "z")
    done = _disky(native)
    assert done.returncode == 1
    assert b"keys; _SUCCESS.json records" in done.stderr
    with pytest.raises(ValueError, match=re.escape("keys; _SUCCESS.json records")):
        load_adapter(REPO, "disky").count_rows(b"", "adaptive", native_root=str(native))


def test_disky_serial_refuses_a_listing_of_several_ranges(tmp_path: Path) -> None:
    native = _disky_product(tmp_path)
    done = _disky(native, "serial")
    assert done.returncode == 1
    assert b"a serial run records one" in done.stderr
    with pytest.raises(ValueError, match="a serial run records one"):
        load_adapter(REPO, "disky").count_rows(b"", "serial", native_root=str(native))


def test_disky_refuses_a_row_without_a_size(tmp_path: Path) -> None:
    native = tmp_path / "native"
    _write_disky_listing(native, [("b", "k", None, "2026-12-16 00:00:00+00", 1, None, '"e"')])
    done = _disky(native)
    assert done.returncode == 1
    assert b"has no size" in done.stderr
    with pytest.raises(ValueError, match="has no size"):
        load_adapter(REPO, "disky").count_rows(b"", "adaptive", native_root=str(native))


def test_disky_normaliser_takes_an_omitted_prefix(tmp_path: Path) -> None:
    native = _disky_product(tmp_path, "serial")
    done = subprocess.run(
        [str(adapter_path("disky")), "serial", "--dataset", str(native / "listing")],
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert len(done.stdout.splitlines()) == len(DISKY_KEYS)
