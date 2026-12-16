"""The replay probe's plan and its acceptance arithmetic.

The probe (``benchmark/probe``, a study-owned Go program) sends ListObjectsV2
requests of each shape the replay server prices and checks every answer
against a **plan**: the requests and what each answer must contain, derived
here from a fixture's own key listing with DuckDB and no Swath code, plus the
run's frozen design. Its client-side latencies are then read against the
served deadlines by :func:`acceptance`, a pure function whose tolerances are
parameters recorded in its output. Neither decides anything about the
instrument by itself; see ``docs/instrument.md`` § *The client-side probe*.

``python -m benchmark.replay_probe plan FIXTURE_DIR OUT ...`` writes a plan
and prints its SHA-256; ``python -m benchmark.replay_probe accept SUMMARY
...`` prints the acceptance table for a probe summary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import sys
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import duckdb

from benchmark import replay, replay_fixture

PLAN_SCHEMA = "s3-listing-study/replay-probe-plan/2"
PAGE_SIZE = 1000
SHAPES = ("worker_page", "pivot_probe", "structure_probe")
LOADS = ("serial", "half", "target")
DEFAULT_COUNTS = {"worker_page": 128, "pivot_probe": 256, "structure_probe": 64}
DEFAULT_MAX_DEPTH = 3
DEFAULT_MIX = {"worker_page": 8, "pivot_probe": 1, "structure_probe": 1}
# The one policy the probe implements, stated in every plan so it is frozen
# with the rest of the design (benchmark/probe/plan.go connectionPolicy).
CONNECTION_POLICY = (
    "one keep-alive connection per worker, opened in each stage's warm-up and closed after "
    "the stage; never re-sent; a failed or closed connection is reopened for that worker's "
    "next request and counted"
)
SHAPE_TIMER = "swath.replay.request.latency"
HTTP_TIMER = "swath.replay.http.request.latency"


class ProbeError(ValueError):
    """A fixture, plan, or summary the probe cannot use."""


# ---------------------------------------------------------------------------
# The plan


def _fixture_source(fixture: Path) -> tuple[str, str, list[Path], str]:
    """The fixture's layout, digest, Parquet files and key column.

    The digest is computed by the same functions a case's ``fixture_sha256`` is,
    so a probe plan names the fixture exactly as a case does.
    """
    manifest = fixture / replay.SEEKPARQUET_MANIFEST_NAME
    if manifest.is_file():
        digest = replay_fixture.seekparquet_identity(fixture)
        document = json.loads(manifest.read_bytes())
        column = str((document.get("key") or {}).get("column") or "key")
        parts = [fixture / str(part["path"]) for part in document["parts"]]
        return replay.FIXTURE_LAYOUT_SEEKPARQUET, digest, parts, column
    digest, _rows = replay_fixture.fixture_manifest(fixture)
    parts = sorted(path for path in fixture.glob("*.parquet") if path.is_file())
    return replay.FIXTURE_LAYOUT_PARTS, digest, parts, "key"


def _load_keys(connection: duckdb.DuckDBPyConnection, fixture: Path) -> tuple[str, str, int]:
    """Materialise the keys the server serves, in byte order, as table ``keys(i, k, kb)``.

    Which rows those are depends on the layout, as it does for the v0.6.0
    server. A SeekParquet dataset is served whole: its reader treats any
    ``row_type`` column as an ordinary column. Java-era parts are served only
    when every row group is provably ``OBJECT`` (the legacy reader refuses
    ``mixed_row_types``), so such a part with any other row is refused here.

    ``kb`` is the key's bytes, which every ordering and digest uses; ``k`` is
    the same key as text, for prefix arithmetic. A key that is not valid UTF-8
    fails the decode. An empty key, or one holding a NUL (which the server
    refuses in a ``start-after`` or ``prefix``), is refused rather than worked
    around.
    """
    layout, digest, parts, column = _fixture_source(fixture)
    paths = [str(path) for path in parts]
    with_types = {
        str(row[0]): str(row[1])
        for row in connection.execute("DESCRIBE SELECT * FROM read_parquet(?)", [paths]).fetchall()
    }
    if with_types.get(column) not in {"BLOB", "VARCHAR"}:
        raise ProbeError(f"fixture key column {column!r} is {with_types.get(column)!r}")
    if layout == replay.FIXTURE_LAYOUT_PARTS and "row_type" in with_types:
        other = _scalar(
            connection,
            "SELECT count(*) FROM read_parquet(?) WHERE row_type IS DISTINCT FROM 'OBJECT'",
            [paths],
        )
        if other:
            raise ProbeError(
                f"Java-era parts hold {other} rows that are not OBJECT, which the server refuses"
            )
    raw = f'"{column}"'
    connection.execute(
        f"""
        CREATE TEMP TABLE source AS
        SELECT CASE WHEN typeof({raw}) = 'BLOB' THEN {raw}::BLOB
                    ELSE encode({raw}::VARCHAR) END AS kb
        FROM read_parquet(?)
        """,
        [paths],
    )
    connection.execute(
        """
        CREATE TEMP TABLE keys AS
        SELECT row_number() OVER (ORDER BY kb) - 1 AS i, decode(kb) AS k, kb
        FROM source ORDER BY kb
        """
    )
    total = _scalar(connection, "SELECT count(*) FROM keys")
    if total == 0:
        raise ProbeError("fixture has no objects")
    if total != _scalar(connection, "SELECT count(DISTINCT kb) FROM keys"):
        raise ProbeError("fixture has duplicate keys")
    if _scalar(connection, "SELECT count(*) FROM keys WHERE k IS NULL OR k = ''"):
        raise ProbeError("fixture has an empty key, which the probe does not support")
    if _scalar(connection, "SELECT count(*) FROM keys WHERE strpos(k, chr(0)) > 0"):
        raise ProbeError("fixture has a key holding a NUL, which the probe does not support")
    return layout, digest, total


def _scalar(connection: duckdb.DuckDBPyConnection, query: str, params: object = None) -> int:
    row = connection.execute(query, params).fetchone()
    assert row is not None
    return int(row[0])


def _strata(rng: random.Random, low: int, high: int, count: int) -> list[int]:
    """``count`` indices in [low, high), one drawn from each of equal integer strata.

    Stratum n is [low + span*n//count, low + span*(n+1)//count), so every index
    is reachable and a count at least the span selects every index.
    """
    span = high - low
    count = min(count, span)
    if count <= 0:
        return []
    return [
        rng.randrange(low + span * n // count, low + span * (n + 1) // count) for n in range(count)
    ]


def entry_digest(entries: Iterable[bytes]) -> str:
    """SHA-256 over each entry framed by its length as an eight-byte big-endian integer."""
    digest = hashlib.sha256()
    for entry in entries:
        digest.update(len(entry).to_bytes(8, "big") + entry)
    return digest.hexdigest()


def _expect(objects: Sequence[bytes], prefixes: Sequence[bytes], truncated: bool) -> dict[str, Any]:
    entries = sorted([*objects, *prefixes])
    return {
        "count": len(entries),
        "objects": len(objects),
        "prefixes": len(prefixes),
        "first": entries[0].decode() if entries else "",
        "last": entries[-1].decode() if entries else "",
        "truncated": truncated,
        "objects_sha256": entry_digest(objects),
        "prefixes_sha256": entry_digest(prefixes),
    }


def _ordered_requests(
    connection: duckdb.DuckDBPyConnection,
    rng: random.Random,
    total: int,
    shape: str,
    count: int,
    max_keys: int,
) -> list[dict[str, Any]]:
    """Delimiter-free requests from anchors spread over the keyspace.

    A request's ``start_after`` is an existing key, so its answer is the next
    ``max_keys`` keys in byte order. The first worker page starts at the
    beginning of the listing, as a walk does.
    """
    anchors = _strata(rng, 0, total, count)
    if shape == "worker_page" and anchors:
        anchors[0] = -1
    requests = []
    for n, anchor in enumerate(anchors):
        rows = connection.execute(
            "SELECT kb FROM keys WHERE i BETWEEN ? AND ? ORDER BY i",
            [max(anchor, 0), anchor + max_keys + 1],
        ).fetchall()
        keys = [bytes(row[0]) for row in rows]
        start_after = keys.pop(0).decode() if anchor >= 0 else ""
        page = keys[:max_keys]
        requests.append(
            {
                "id": f"{shape}-{n:05d}",
                "shape": shape,
                "prefix": "",
                "delimiter": "",
                "start_after": start_after,
                "max_keys": max_keys,
                "expect": _expect(page, [], len(keys) > max_keys),
            }
        )
    return requests


def _structure_requests(
    connection: duckdb.DuckDBPyConnection, rng: random.Random, count: int, max_depth: int
) -> list[dict[str, Any]]:
    """First ``/``-delimited pages of the root and of directory prefixes spread over the tree.

    A directory prefix is a key's leading segments through its first to
    ``max_depth``-th ``/``. Each answer is S3's rollup of the keys under it: a
    key with another ``/`` after the prefix contributes the common prefix
    through that ``/``, any other key itself, in byte order, ``max_keys`` at most.
    """
    if max_depth < 1:
        raise ProbeError("max_depth must be at least 1")
    connection.execute(
        f"""
        CREATE TEMP TABLE directories AS
        WITH all_prefixes AS (
            SELECT DISTINCT unnest(
                list_transform(
                    range(1, least(len(string_split(k, '/')), {int(max_depth) + 1})),
                    d -> array_to_string(string_split(k, '/')[1:d], '/') || '/'
                )
            ) AS p
            FROM keys
        )
        SELECT row_number() OVER (ORDER BY encode(p)) - 1 AS r, p FROM all_prefixes
        """
    )
    directories = _scalar(connection, "SELECT count(*) FROM directories")
    chosen = _strata(rng, 0, directories, max(0, count - 1))
    rows = connection.execute(
        "SELECT p FROM directories WHERE r IN (SELECT unnest(?::BIGINT[])) ORDER BY r",
        [chosen],
    ).fetchall()
    prefixes = ["", *(str(row[0]) for row in rows)]
    requests = []
    for n, prefix in enumerate(prefixes):
        entries = connection.execute(
            """
            WITH under AS (
                SELECT substr(k, length(?) + 1) AS rest, k FROM keys
                WHERE kb >= encode(?) AND (? = '' OR kb < encode(?))
            ),
            rolled AS (
                SELECT DISTINCT
                    CASE WHEN strpos(rest, '/') > 0
                         THEN ? || substr(rest, 1, strpos(rest, '/')) ELSE k END AS entry,
                    strpos(rest, '/') > 0 AS is_prefix
                FROM under
            )
            SELECT encode(entry), is_prefix FROM rolled ORDER BY encode(entry) LIMIT ?
            """,
            [prefix, prefix, prefix, prefix[:-1] + "0", prefix, PAGE_SIZE + 1],
        ).fetchall()
        page = entries[:PAGE_SIZE]
        requests.append(
            {
                "id": f"structure_probe-{n:05d}",
                "shape": "structure_probe",
                "prefix": prefix,
                "delimiter": "/",
                "start_after": "",
                "max_keys": PAGE_SIZE,
                "expect": _expect(
                    [bytes(entry) for entry, is_prefix in page if not is_prefix],
                    [bytes(entry) for entry, is_prefix in page if is_prefix],
                    len(entries) > PAGE_SIZE,
                ),
            }
        )
    return requests


def design(
    *,
    target_concurrency: int,
    durations_s: Mapping[str, float],
    warmup_s: float,
    start_stagger_ms: float,
    min_observations: int,
    mix: Mapping[str, int] = DEFAULT_MIX,
) -> dict[str, Any]:
    """The frozen run design a plan carries: phases, loads, durations, stagger, minima.

    Every phase runs at every load in :data:`LOADS`: one request at a time,
    half the target, the target. The phases are each shape alone and then the
    mixture.
    """
    if target_concurrency < 2:
        raise ProbeError("target_concurrency must be at least 2")
    if set(durations_s) != set(LOADS) or min(durations_s.values()) <= 0:
        raise ProbeError(f"durations_s must give each of {LOADS} a positive length")
    if warmup_s <= 0 or start_stagger_ms < 0 or min_observations < 1:
        raise ProbeError("warmup_s, start_stagger_ms or min_observations is out of range")
    if set(mix) - set(SHAPES) or min(mix.values(), default=0) < 0 or not any(mix.values()):
        raise ProbeError(f"mix must weight some of {SHAPES}")
    return {
        "target_concurrency": target_concurrency,
        "phases": [
            *({"name": shape, "mix": {shape: 1}} for shape in SHAPES),
            {"name": "mixed", "mix": {shape: mix[shape] for shape in SHAPES if mix.get(shape)}},
        ],
        "loads": list(LOADS),
        "warmup_s": warmup_s,
        "duration_s": {load: durations_s[load] for load in LOADS},
        "start_stagger_ms": start_stagger_ms,
        "min_observations": min_observations,
        "connection_policy": CONNECTION_POLICY,
    }


def _line(document: Mapping[str, Any]) -> bytes:
    return (
        json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()


def generate_plan(
    fixture: Path,
    *,
    seed: int,
    run_design: Mapping[str, Any],
    counts: Mapping[str, int] = DEFAULT_COUNTS,
    max_depth: int = DEFAULT_MAX_DEPTH,
) -> bytes:
    """The plan for ``fixture``: a header line, then one request per line.

    Deterministic for one fixture, seed, design and set of counts. The header
    records the fixture digest and layout the plan was derived from, the
    design, and the SHA-256 of the request lines (``body_sha256``), which the
    probe checks byte for byte.
    """
    if set(counts) != set(SHAPES) or any(value < 0 for value in counts.values()):
        raise ProbeError(f"counts must give each of {SHAPES} a non-negative number")
    rng = random.Random(seed)
    with duckdb.connect() as connection:
        layout, digest, total = _load_keys(connection, fixture)
        requests = [
            *_ordered_requests(
                connection, rng, total, "worker_page", counts["worker_page"], PAGE_SIZE
            ),
            *_ordered_requests(connection, rng, total, "pivot_probe", counts["pivot_probe"], 1),
            *_structure_requests(connection, rng, counts["structure_probe"], max_depth),
        ]
    body = b"".join(_line(request) for request in requests)
    header = {
        "schema": PLAN_SCHEMA,
        "fixture_sha256": digest,
        "fixture_layout": layout,
        "objects": total,
        "seed": seed,
        "counts": {shape: sum(1 for r in requests if r["shape"] == shape) for shape in SHAPES},
        "generator": f"benchmark.replay_probe, duckdb {duckdb.__version__}",
        "design": dict(run_design),
        "body_sha256": hashlib.sha256(body).hexdigest(),
    }
    return _line(header) + body


def plan_header(data: bytes) -> dict[str, Any]:
    """A plan's header, checked against its body; the request lines are the probe's to check."""
    head, newline, body = data.partition(b"\n")
    if not newline:
        raise ProbeError("plan has no request lines")
    header: dict[str, Any] = json.loads(head)
    if header.get("schema") != PLAN_SCHEMA:
        raise ProbeError(f"plan schema is {header.get('schema')!r}, not {PLAN_SCHEMA!r}")
    if hashlib.sha256(body).hexdigest() != header.get("body_sha256"):
        raise ProbeError("plan body does not match its header's body_sha256")
    return header


def check_plan_binding(header: Mapping[str, Any], config: replay.ReplayConfig) -> None:
    """Refuse a plan derived from another fixture than the one the case serves."""
    backend = config.backend
    if header.get("fixture_sha256") != backend.fixture_sha256:
        raise ProbeError(
            f"plan was derived from fixture {header.get('fixture_sha256')}, "
            f"the case serves {backend.fixture_sha256}"
        )
    if header.get("fixture_layout") != backend.fixture_layout:
        raise ProbeError(
            f"plan was derived from a {header.get('fixture_layout')} fixture, "
            f"the case serves a {backend.fixture_layout} one"
        )


def planned_seconds(run_design: Mapping[str, Any]) -> float:
    """The probe's planned run time, warm-ups included, drains and boundaries excluded."""
    per_phase = sum(
        float(run_design["warmup_s"]) + float(v) for v in run_design["duration_s"].values()
    )
    return len(run_design["phases"]) * per_phase


# ---------------------------------------------------------------------------
# Acceptance


@dataclass(frozen=True)
class Tolerances:
    """How far client-side figures may sit from the served deadline.

    These are delivery requirements. A median below ``median_low`` times the
    deadline means the hold was not applied; above ``median_high`` the client
    saw more than the deadline. The client is bound (the row is ``void``, not
    failed) when its own CPU use reaches ``max_client_cpu`` of its allocation.
    """

    median_low: float = 0.98
    median_high: float = 1.05
    p99_high: float = 1.15
    min_concurrency: float = 0.95
    max_client_cpu: float = 0.80


DEFAULT_TOLERANCES = Tolerances()


def served_deadlines_ms(config: replay.ReplayConfig) -> dict[str, float]:
    """The hold the server applies per shape, in milliseconds; empty without injection."""
    backend = config.backend
    if backend.latency_deadlines_ms is None:
        return {}
    assert backend.latency_scale is not None
    return {
        shape: replay.served_deadline_ns(base, backend.latency_scale) / 1e6
        for shape, base in backend.latency_deadlines_ms
    }


def _boundary_scrape(boundary: object) -> Mapping[str, Any] | None:
    if not isinstance(boundary, Mapping):
        return None
    server = boundary.get("server")
    if isinstance(server, Mapping) and isinstance(server.get("body"), Mapping):
        return {"metrics": server["body"]}
    return None


def _server_view(stage: Mapping[str, Any], shape: str) -> dict[str, float | None] | None:
    """What the server's own meters say about the stage, from its two boundary scrapes.

    Nothing is in flight at either boundary, so the deltas hold this stage's
    requests and no others. The shape timer is what the timing grade reads;
    the HTTP timer runs from arrival to the start of the write, so it includes
    the wait for an execution slot. ``None`` when a scrape is missing.
    """
    before, after = _boundary_scrape(stage.get("at_start")), _boundary_scrape(stage.get("at_end"))
    if before is None or after is None:
        return None

    def delta(
        name: str, kind: str, tags: Mapping[str, str], field: str, absent_is_zero: bool = False
    ) -> float | None:
        # Only the overrun counter is published at its first event; every
        # other meter here exists from startup, so its absence is not zero.
        return replay._meter_delta(
            before,
            after,
            name=name,
            kind=kind,
            tags=tags,
            field=field,
            absent_is_zero=absent_is_zero,
        )

    def mean(name: str, tags: Mapping[str, str]) -> float | None:
        count, total = delta(name, "timer", tags, "count"), delta(name, "timer", tags, "sum_ms")
        if count is None or total is None or count == 0:
            return None
        return total / count

    return {
        "shape_requests": delta(SHAPE_TIMER, "timer", {"shape": shape}, "count"),
        "shape_mean_ms": mean(SHAPE_TIMER, {"shape": shape}),
        "http_mean_ms": mean(HTTP_TIMER, {}),
        "overruns": delta(
            replay.INJECT_OVERRUN_COUNTER, "counter", {"shape": shape}, "count", True
        ),
        "errors": delta(replay.ERROR_COUNTER, "counter", {}, "count"),
    }


def _cpuset_busy(lines: object, cpus: Collection[int]) -> tuple[int, int] | None:
    """Busy and total jiffies of ``cpus`` from raw ``/proc/stat`` per-CPU lines."""
    if not isinstance(lines, list):
        return None
    busy = total = 0
    found: set[int] = set()
    for line in lines:
        name, _, rest = str(line).partition(" ")
        index = name.removeprefix("cpu")
        if not index.isdigit() or int(index) not in cpus:
            continue
        fields = [int(value) for value in rest.split()]
        idle = fields[3] + (fields[4] if len(fields) > 4 else 0)
        total += sum(fields)
        busy += sum(fields) - idle
        found.add(int(index))
    return (busy, total) if found == set(cpus) else None


def _stage_cpu(
    stage: Mapping[str, Any], allocation: float, server_cpus: Collection[int] | None
) -> tuple[float | None, float | None]:
    """The probe's CPU share of its allocation, and the server cpuset's busy share, over the stage.

    The probe's share is CPU-seconds between the two boundary readings over the
    time between those same readings; ``None`` when either is missing.
    """
    start, end = stage.get("at_start"), stage.get("at_end")
    if not isinstance(start, Mapping) or not isinstance(end, Mapping):
        return None, None
    client = None
    if start.get("cpu_seconds") is not None and end.get("cpu_seconds") is not None:
        seconds = (int(end["cpu_at_ns"]) - int(start["cpu_at_ns"])) / 1e9
        if seconds > 0:
            client = (float(end["cpu_seconds"]) - float(start["cpu_seconds"])) / (
                seconds * allocation
            )
    server = None
    if server_cpus:
        a = _cpuset_busy(start.get("proc_stat"), server_cpus)
        b = _cpuset_busy(end.get("proc_stat"), server_cpus)
        if a is not None and b is not None and b[1] > a[1]:
            server = (b[0] - a[0]) / (b[1] - a[1])
    return client, server


def _finite(*values: object) -> bool:
    return all(
        isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in values
    )


def acceptance(
    summary: Mapping[str, Any],
    deadlines_ms: Mapping[str, float],
    *,
    tolerances: Tolerances = DEFAULT_TOLERANCES,
    cpu_allocation: float | None = None,
    server_cpus: Collection[int] | None = None,
) -> dict[str, Any]:
    """One row per phase, load and shape the plan's design requires, read against the deadlines.

    The required rows are the design's phases times its loads times each shape
    its mix weights; a row the summary does not hold is still reported. Each
    row states its figures, the deadline, every check, and a verdict:

    - ``insufficient``: the stage is missing, it holds fewer than the design's
      minimum observations of the shape, a latency statistic is missing or not
      finite, the server's boundary scrapes are missing, or no deadline was
      injected for the shape;
    - ``void``: the probe's CPU evidence is missing, or its CPU use reached
      the limit, so its latencies measure the client;
    - ``fail``: a check failed;
    - ``pass``: every check passed.

    ``overall`` is ``pass`` only when every required row passes. Missing data
    never passes. ``cpu_allocation`` is the CPUs the probe was given, by
    default the count it saw itself; ``server_cpus`` is the server's cpuset,
    for its busy share per stage (reported, not checked).
    """
    plan = summary.get("plan") or {}
    run_design = (plan.get("header") or {}).get("design")
    if not isinstance(run_design, Mapping):
        raise ProbeError("summary carries no plan design")
    allocation = float(
        cpu_allocation if cpu_allocation is not None else summary["runtime"]["num_cpu"]
    )
    if allocation <= 0:
        raise ProbeError("cpu allocation must be positive")
    minimum = int(run_design["min_observations"])
    stages = {(s.get("phase"), s.get("load")): s for s in summary.get("stages") or []}
    rows: list[dict[str, Any]] = []
    for phase in run_design["phases"]:
        for load in run_design["loads"]:
            stage = stages.get((phase["name"], load))
            for shape in SHAPES:
                if not phase["mix"].get(shape):
                    continue
                rows.append(
                    _row(stage, phase["name"], load, shape, deadlines_ms.get(shape),
                         tolerances, minimum, allocation, server_cpus)
                )  # fmt: skip
    verdicts = {row["verdict"] for row in rows}
    overall = "pass" if verdicts == {"pass"} else next(
        v for v in ("fail", "void", "insufficient") if v in verdicts
    )  # fmt: skip
    return {
        "tolerances": asdict(tolerances),
        "min_observations": minimum,
        "deadlines_ms": dict(deadlines_ms),
        "cpu_allocation": allocation,
        "overall": overall,
        "rows": rows,
    }


def _row(
    stage: Mapping[str, Any] | None,
    phase: str,
    load: str,
    shape: str,
    deadline: float | None,
    tolerances: Tolerances,
    minimum: int,
    allocation: float,
    server_cpus: Collection[int] | None,
) -> dict[str, Any]:
    row: dict[str, Any] = {"phase": phase, "load": load, "shape": shape, "deadline_ms": deadline}
    reasons: list[str] = []
    if stage is None:
        return {**row, "verdict": "insufficient", "reasons": ["the stage is missing"]}
    stats = (stage.get("shapes") or {}).get(shape) or {}
    latency = stats.get("latency_ms") or {}
    median, p99 = latency.get("median"), latency.get("p99")
    target = int(stage["concurrency"])
    achieved = float(stage["achieved_mean_concurrency"])
    client_cpu, server_cpu = _stage_cpu(stage, allocation, server_cpus)
    server = _server_view(stage, shape)
    count = int(stats.get("count") or 0)
    checks: dict[str, bool | None] = {
        "clean": stats.get("errors") == 0
        and stats.get("mismatches") == 0
        and stats.get("new_connections") == 0,
        "concurrency_reached": achieved >= tolerances.min_concurrency * target,
        "client_not_bound": None if client_cpu is None else client_cpu < tolerances.max_client_cpu,
        "injection_seen": None,
        "median_within": None,
        "p99_within": None,
    }
    median_ratio = p99_ratio = None
    if deadline and _finite(median, p99):
        median_ratio, p99_ratio = float(median) / deadline, float(p99) / deadline  # type: ignore[arg-type]
        checks["injection_seen"] = median_ratio >= tolerances.median_low
        checks["median_within"] = tolerances.median_low <= median_ratio <= tolerances.median_high
        checks["p99_within"] = p99_ratio <= tolerances.p99_high
    if count < minimum:
        reasons.append(f"{count} observations, fewer than the plan's {minimum}")
    if not _finite(median, p99):
        reasons.append("latency statistics are missing or not finite")
    if not deadline:
        reasons.append("no deadline was injected for this shape")
    if server is None:
        reasons.append("the server's boundary scrapes are missing")
    if reasons:
        verdict = "insufficient"
    elif client_cpu is None:
        verdict, reasons = "void", ["the probe's CPU readings are missing"]
    elif checks["client_not_bound"] is False:
        verdict, reasons = "void", [f"the probe used {client_cpu:.0%} of its CPU allocation"]
    elif all(checks.values()):
        verdict = "pass"
    else:
        verdict = "fail"
        reasons = [name for name, ok in checks.items() if ok is False]
    return {
        **row,
        "count": count,
        "errors": stats.get("errors"),
        "mismatches": stats.get("mismatches"),
        "new_connections": stats.get("new_connections"),
        "median_ms": median,
        "p99_ms": p99,
        "median_ratio": median_ratio,
        "p99_ratio": p99_ratio,
        "target_concurrency": target,
        "achieved_mean_concurrency": achieved,
        "client_cpu_fraction": client_cpu,
        "server_cpu_fraction": server_cpu,
        "server": server,
        "checks": checks,
        "verdict": verdict,
        "reasons": reasons,
    }


def render_table(result: Mapping[str, Any]) -> str:
    """The acceptance rows as a fixed-width table for a terminal."""

    def number(value: object, digits: int = 2) -> str:
        return f"{value:.{digits}f}" if isinstance(value, int | float) else "-"

    lines = [
        f"{'phase':<16}{'load':<7}{'shape':<16}{'n':>7}{'err':>4}{'mis':>4}{'deadl':>7}"
        f"{'median':>8}{'p99':>8}{'conc':>7}{'cpu':>6}{'srvcpu':>7}{'srv-shp':>8}{'srv-http':>9}"
        "  verdict"
    ]
    for row in result["rows"]:
        server = row.get("server") or {}
        lines.append(
            f"{row['phase']:<16}{row['load']:<7}{row['shape']:<16}{row.get('count', 0):>7}"
            f"{row.get('errors') or 0:>4}{row.get('mismatches') or 0:>4}"
            f"{number(row['deadline_ms'], 1):>7}{number(row.get('median_ms')):>8}"
            f"{number(row.get('p99_ms')):>8}{number(row.get('achieved_mean_concurrency'), 1):>7}"
            f"{number(row.get('client_cpu_fraction')):>6}{number(row.get('server_cpu_fraction')):>7}"
            f"{number(server.get('shape_mean_ms')):>8}{number(server.get('http_mean_ms')):>9}"
            f"  {row['verdict']}"
        )
    lines.append(f"overall: {result['overall']}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Command line


def _parse_mapping(value: str, keys: Sequence[str], kind: type) -> dict[str, Any]:
    mapping: dict[str, Any] = {}
    for pair in value.split(","):
        name, _, number = pair.partition("=")
        if name not in keys:
            raise argparse.ArgumentTypeError(f"unknown name {name!r}, expected one of {keys}")
        mapping[name] = kind(number)
    return mapping


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.replay_probe")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="derive a probe plan from a staged fixture")
    plan.add_argument("fixture", type=Path, help="SeekParquet dataset or directory of parts")
    plan.add_argument("output", type=Path, help="plan file to create")
    plan.add_argument("--seed", type=int, required=True)
    plan.add_argument("--target-concurrency", type=int, required=True)
    plan.add_argument(
        "--durations-s",
        type=lambda v: _parse_mapping(v, LOADS, float),
        default={"serial": 60.0, "half": 60.0, "target": 60.0},
        help="measured length per load, e.g. serial=60,half=60,target=60",
    )
    plan.add_argument("--warmup-s", type=float, default=10.0)
    plan.add_argument("--start-stagger-ms", type=float, default=100.0)
    plan.add_argument("--min-observations", type=int, default=200)
    plan.add_argument(
        "--mix",
        type=lambda v: _parse_mapping(v, SHAPES, int),
        default=DEFAULT_MIX,
        help="shape weights of the mixed phase",
    )
    for shape in SHAPES:
        plan.add_argument(f"--{shape.replace('_', '-')}s", type=int, default=DEFAULT_COUNTS[shape])
    plan.add_argument("--max-depth", type=int, default=DEFAULT_MAX_DEPTH)
    accept = commands.add_parser("accept", help="read a probe summary against deadlines")
    accept.add_argument("summary", type=Path)
    accept.add_argument(
        "--deadlines-ms",
        type=lambda v: _parse_mapping(v, SHAPES, float),
        default={},
        help="served deadline per shape, e.g. worker_page=85,pivot_probe=35",
    )
    accept.add_argument("--cpu-allocation", type=float)
    accept.add_argument("--server-cpus", help="the server's cpuset, e.g. 0,2")
    for field, default in asdict(Tolerances()).items():
        accept.add_argument(f"--{field.replace('_', '-')}", type=type(default), default=default)
    accept.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            if args.output.exists():
                raise ProbeError(f"refusing to overwrite {args.output}")
            run_design = design(
                target_concurrency=args.target_concurrency,
                durations_s=args.durations_s,
                warmup_s=args.warmup_s,
                start_stagger_ms=args.start_stagger_ms,
                min_observations=args.min_observations,
                mix=args.mix,
            )
            counts = {shape: getattr(args, f"{shape}s") for shape in SHAPES}
            data = generate_plan(
                args.fixture,
                seed=args.seed,
                run_design=run_design,
                counts=counts,
                max_depth=args.max_depth,
            )
            args.output.write_bytes(data)
            print(hashlib.sha256(data).hexdigest())
            return 0
        tolerances = Tolerances(**{f: getattr(args, f) for f in asdict(Tolerances())})
        server_cpus = (
            {int(cpu) for cpu in args.server_cpus.split(",")} if args.server_cpus else None
        )
        result = acceptance(
            json.loads(args.summary.read_text()),
            args.deadlines_ms,
            tolerances=tolerances,
            cpu_allocation=args.cpu_allocation,
            server_cpus=server_cpus,
        )
        print(json.dumps(result, indent=2) if args.json else render_table(result))
        return 0
    except (ProbeError, replay.ReplayError, OSError, KeyError, duckdb.Error) as exc:
        print(f"replay_probe: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
