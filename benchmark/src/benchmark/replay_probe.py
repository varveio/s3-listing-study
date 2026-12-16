"""The replay probe's plan and its acceptance arithmetic.

The probe (``benchmark/probe``, a study-owned Go program) sends ListObjectsV2
requests of each shape the replay server prices and checks every answer
against a **plan**: the requests and what each answer must contain, derived
here from a fixture's own key listing with DuckDB and no Swath code. Its
client-side latencies are then read against the injected deadlines by
:func:`acceptance`, a pure function whose tolerances are parameters recorded
in its output. Neither decides anything about the instrument by itself; see
``docs/instrument.md`` § *The client-side probe*.

``python -m benchmark.replay_probe plan FIXTURE_DIR OUT`` writes a plan and
prints its SHA-256; ``python -m benchmark.replay_probe accept SUMMARY ...``
prints the acceptance table for a probe summary.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import duckdb

from benchmark import replay, replay_fixture

PLAN_SCHEMA = "s3-listing-study/replay-probe-plan/1"
PAGE_SIZE = 1000
SHAPES = ("worker_page", "pivot_probe", "structure_probe")
DEFAULT_COUNTS = {"worker_page": 128, "pivot_probe": 256, "structure_probe": 64}
DEFAULT_MAX_DEPTH = 3
SHAPE_TIMER = "swath.replay.request.latency"
HTTP_TIMER = "swath.replay.http.request.latency"


class ProbeError(ValueError):
    """A fixture, plan, or summary the probe cannot use."""


# ---------------------------------------------------------------------------
# The plan


def _fixture_source(fixture: Path) -> tuple[str, str, list[Path], str, bool]:
    """The fixture's layout, digest, Parquet files, key column, and whether it has row_type.

    The digest is computed by the same functions a plan's ``fixture_sha256`` is,
    so a probe plan names the fixture exactly as a case does.
    """
    manifest = fixture / replay.SEEKPARQUET_MANIFEST_NAME
    if manifest.is_file():
        digest = replay_fixture.seekparquet_identity(fixture)
        document = json.loads(manifest.read_bytes())
        column = str((document.get("key") or {}).get("column") or "key")
        parts = [fixture / str(part["path"]) for part in document["parts"]]
        layout = replay.FIXTURE_LAYOUT_SEEKPARQUET
    else:
        digest, _rows = replay_fixture.fixture_manifest(fixture)
        column = "key"
        parts = sorted(path for path in fixture.glob("*.parquet") if path.is_file())
        layout = replay.FIXTURE_LAYOUT_PARTS
    with duckdb.connect() as connection:
        columns = {
            str(row[0]): str(row[1])
            for row in connection.execute(
                "DESCRIBE SELECT * FROM read_parquet(?)", [[str(path) for path in parts]]
            ).fetchall()
        }
    if columns.get(column) not in {"BLOB", "VARCHAR"}:
        raise ProbeError(f"fixture key column {column!r} is {columns.get(column)!r}")
    return layout, digest, parts, column, "row_type" in columns


def _load_keys(connection: duckdb.DuckDBPyConnection, fixture: Path) -> tuple[str, str, int]:
    """Materialise the fixture's object keys in byte order as table ``keys(i, k, kb)``.

    ``kb`` is the key's bytes, which every ordering uses; ``k`` is the same key
    as text, for prefix arithmetic. A key that is not valid UTF-8 cannot be
    sent in a request and fails the decode, which refuses the fixture.
    """
    layout, digest, parts, column, has_row_type = _fixture_source(fixture)
    raw = f'"{column}"'
    connection.execute(
        f"""
        CREATE TEMP TABLE source AS
        SELECT CASE WHEN typeof({raw}) = 'BLOB' THEN {raw}::BLOB
                    ELSE encode({raw}::VARCHAR) END AS kb
        FROM read_parquet(?)
        {"WHERE row_type = 'OBJECT'" if has_row_type else ""}
        """,
        [[str(path) for path in parts]],
    )
    connection.execute(
        """
        CREATE TEMP TABLE keys AS
        SELECT row_number() OVER (ORDER BY kb) - 1 AS i, decode(kb) AS k, kb
        FROM source ORDER BY kb
        """
    )
    total = _scalar(connection, "SELECT count(*) FROM keys")
    distinct = _scalar(connection, "SELECT count(DISTINCT kb) FROM keys")
    if total != distinct:
        raise ProbeError(f"fixture has {total - distinct} duplicate keys")
    if total == 0:
        raise ProbeError("fixture has no objects")
    return layout, digest, total


def _scalar(connection: duckdb.DuckDBPyConnection, query: str) -> int:
    row = connection.execute(query).fetchone()
    assert row is not None
    return int(row[0])


def _strata(rng: random.Random, low: int, high: int, count: int) -> list[int]:
    """``count`` indices in [low, high), one drawn from each of equal strata, ascending."""
    span = high - low
    if span <= 0 or count <= 0:
        return []
    count = min(count, span)
    return [low + (span * n) // count + rng.randrange(max(1, span // count)) for n in range(count)]


def _keys_at(connection: duckdb.DuckDBPyConnection, indices: Sequence[int]) -> dict[int, str]:
    if not indices:
        return {}
    rows = connection.execute(
        "SELECT i, k FROM keys WHERE i IN (SELECT unnest(?::BIGINT[]))", [sorted(set(indices))]
    ).fetchall()
    return {int(i): str(k) for i, k in rows}


def _expect(count: int, objects: int, first: str, last: str, truncated: bool) -> dict[str, Any]:
    return {
        "count": count,
        "objects": objects,
        "prefixes": count - objects,
        "first": first,
        "last": last,
        "truncated": truncated,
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
    last = [anchor + min(max_keys, total - (anchor + 1)) for anchor in anchors]
    wanted = [*anchors, *(anchor + 1 for anchor in anchors), *last]
    keys = _keys_at(connection, [index for index in wanted if 0 <= index < total])
    requests = []
    for n, anchor in enumerate(anchors):
        available = total - (anchor + 1)
        returned = min(max_keys, available)
        requests.append(
            {
                "id": f"{shape}-{n:05d}",
                "shape": shape,
                "prefix": "",
                "delimiter": "",
                "start_after": keys[anchor] if anchor >= 0 else "",
                "max_keys": max_keys,
                "expect": _expect(
                    returned,
                    returned,
                    keys[anchor + 1] if returned else "",
                    keys[anchor + returned] if returned else "",
                    available > returned,
                ),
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
            SELECT entry, is_prefix FROM rolled ORDER BY encode(entry) LIMIT ?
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
                    len(page),
                    sum(1 for _entry, is_prefix in page if not is_prefix),
                    str(page[0][0]) if page else "",
                    str(page[-1][0]) if page else "",
                    len(entries) > PAGE_SIZE,
                ),
            }
        )
    return requests


def _line(document: Mapping[str, Any]) -> bytes:
    return (
        json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    ).encode()


def generate_plan(
    fixture: Path,
    *,
    seed: int,
    counts: Mapping[str, int] = DEFAULT_COUNTS,
    max_depth: int = DEFAULT_MAX_DEPTH,
) -> bytes:
    """The plan for ``fixture``: a header line, then one request per line.

    Deterministic for one fixture, seed, and set of counts. The header records
    the fixture digest the plan was derived from and the SHA-256 of the
    request lines (``body_sha256``), which the probe checks byte for byte.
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
        "body_sha256": hashlib.sha256(body).hexdigest(),
    }
    return _line(header) + body


# ---------------------------------------------------------------------------
# Acceptance


@dataclass(frozen=True)
class Tolerances:
    """How far client-side figures may sit from the served deadline.

    A median below ``median_low`` times the deadline means the hold was not
    applied; above ``median_high`` the client saw more than the deadline. The
    client is ``client-bound`` (the phase is void, not failed) when its own CPU
    use reaches ``max_client_cpu`` of its allocation.
    """

    median_low: float = 0.98
    median_high: float = 1.05
    p99_high: float = 1.15
    max_errors: int = 0
    max_mismatches: int = 0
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


def _server_view(stage: Mapping[str, Any], shape: str) -> dict[str, float | None]:
    """What the server's own timers say about the stage's interval, when both scrapes exist.

    The shape timer is what the timing grade reads; the HTTP timer runs from
    arrival to the start of the write, so it includes the wait for an execution
    slot. Both are over every request the server answered in the interval.
    """
    scrapes = [stage.get("server_at_start"), stage.get("server_at_drain")]
    if not all(isinstance(s, Mapping) and isinstance(s.get("body"), Mapping) for s in scrapes):
        return {"shape_mean_ms": None, "http_mean_ms": None, "overruns": None}
    before, after = ({"metrics": s["body"]} for s in scrapes)  # type: ignore[index]

    def mean(name: str, tags: Mapping[str, str]) -> float | None:
        count = replay._meter_delta(
            before, after, name=name, kind="timer", tags=tags, field="count"
        )
        total = replay._meter_delta(
            before, after, name=name, kind="timer", tags=tags, field="sum_ms"
        )
        if count is None or total is None or count == 0:
            return None
        return total / count

    overruns = replay._meter_delta(
        before,
        after,
        name=replay.INJECT_OVERRUN_COUNTER,
        kind="counter",
        tags={"shape": shape},
        field="count",
        absent_is_zero=True,
    )
    return {
        "shape_mean_ms": mean(SHAPE_TIMER, {"shape": shape}),
        "http_mean_ms": mean(HTTP_TIMER, {}),
        "overruns": overruns,
    }


def acceptance(
    summary: Mapping[str, Any],
    deadlines_ms: Mapping[str, float],
    *,
    tolerances: Tolerances = DEFAULT_TOLERANCES,
    cpu_allocation: float | None = None,
) -> dict[str, Any]:
    """One row per stage and shape of a probe summary, read against the served deadlines.

    Each row states its figures, the deadline, and the outcome of every check,
    and an overall ``verdict``: ``pass``, ``fail``, ``void`` (the client was
    CPU-bound, so its latencies measure the client), ``no_deadline`` (nothing
    was injected for the shape, so only the clean and concurrency checks
    apply), or ``empty``. ``cpu_allocation`` is the CPUs the probe was given,
    by default the count it saw itself.
    """
    runtime = summary.get("runtime") or {}
    allocation = float(cpu_allocation if cpu_allocation is not None else runtime["num_cpu"])
    if allocation <= 0:
        raise ProbeError("cpu allocation must be positive")
    rows: list[dict[str, Any]] = []
    for stage in summary["stages"]:
        target = int(stage["target_concurrency"])
        achieved = float(stage["achieved_mean_concurrency"])
        seconds = (int(stage["drained_ns"]) - int(stage["start_ns"])) / 1e9
        cpu_fraction = float(stage["cpu_seconds"]) / (seconds * allocation) if seconds > 0 else None
        for shape in SHAPES:
            stats = (stage.get("shapes") or {}).get(shape)
            if stats is None:
                continue
            latency = stats.get("latency_ms") or {}
            deadline = deadlines_ms.get(shape)
            median, p99 = latency.get("median"), latency.get("p99")
            checks: dict[str, bool | None] = {
                "clean": stats["errors"] <= tolerances.max_errors
                and stats["mismatches"] <= tolerances.max_mismatches,
                "concurrency_reached": achieved >= tolerances.min_concurrency * target,
                "client_not_bound": None
                if cpu_fraction is None
                else cpu_fraction < tolerances.max_client_cpu,
                "injection_seen": None,
                "median_within": None,
                "p99_within": None,
            }
            median_ratio = p99_ratio = None
            if deadline and median is not None and p99 is not None:
                median_ratio, p99_ratio = median / deadline, p99 / deadline
                checks["injection_seen"] = median_ratio >= tolerances.median_low
                checks["median_within"] = (
                    tolerances.median_low <= median_ratio <= tolerances.median_high
                )
                checks["p99_within"] = p99_ratio <= tolerances.p99_high
            if stats["count"] == 0:
                verdict = "empty"
            elif checks["client_not_bound"] is False:
                verdict = "void"
            elif not deadline:
                verdict = "no_deadline"
            else:
                verdict = "pass" if all(v is not False for v in checks.values()) else "fail"
            rows.append(
                {
                    "phase": stage["phase"],
                    "stage": stage["stage"],
                    "shape": shape,
                    "deadline_ms": deadline,
                    "count": stats["count"],
                    "errors": stats["errors"],
                    "mismatches": stats["mismatches"],
                    "median_ms": median,
                    "p99_ms": p99,
                    "median_ratio": median_ratio,
                    "p99_ratio": p99_ratio,
                    "target_concurrency": target,
                    "achieved_mean_concurrency": achieved,
                    "client_cpu_fraction": cpu_fraction,
                    "server": _server_view(stage, shape),
                    "checks": checks,
                    "verdict": verdict,
                }
            )
    return {
        "tolerances": asdict(tolerances),
        "deadlines_ms": dict(deadlines_ms),
        "cpu_allocation": allocation,
        "rows": rows,
    }


def render_table(result: Mapping[str, Any]) -> str:
    """The acceptance rows as a fixed-width table for a terminal."""

    def number(value: float | None, digits: int = 2) -> str:
        return "-" if value is None else f"{value:.{digits}f}"

    header = (
        f"{'phase':<16}{'stage':<11}{'shape':<16}{'n':>7}{'err':>5}{'mis':>5}"
        f"{'deadline':>9}{'median':>9}{'p99':>9}{'conc':>8}{'cpu':>6}"
        f"{'srv-shape':>10}{'srv-http':>9}  verdict"
    )
    lines = [header]
    for row in result["rows"]:
        lines.append(
            f"{row['phase']:<16}{row['stage']:<11}{row['shape']:<16}{row['count']:>7}"
            f"{row['errors']:>5}{row['mismatches']:>5}{number(row['deadline_ms']):>9}"
            f"{number(row['median_ms']):>9}{number(row['p99_ms']):>9}"
            f"{number(row['achieved_mean_concurrency'], 1):>8}"
            f"{number(row['client_cpu_fraction']):>6}"
            f"{number(row['server']['shape_mean_ms']):>10}"
            f"{number(row['server']['http_mean_ms']):>9}  {row['verdict']}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Command line


def _parse_deadlines(value: str) -> dict[str, float]:
    deadlines: dict[str, float] = {}
    for pair in value.split(","):
        shape, _, number = pair.partition("=")
        if shape not in SHAPES:
            raise argparse.ArgumentTypeError(f"unknown shape {shape!r}")
        deadlines[shape] = float(number)
    return deadlines


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m benchmark.replay_probe")
    commands = parser.add_subparsers(dest="command", required=True)
    plan = commands.add_parser("plan", help="derive a probe plan from a staged fixture")
    plan.add_argument("fixture", type=Path, help="SeekParquet dataset or directory of parts")
    plan.add_argument("output", type=Path, help="plan file to create")
    plan.add_argument("--seed", type=int, required=True)
    for shape in SHAPES:
        plan.add_argument(f"--{shape.replace('_', '-')}s", type=int, default=DEFAULT_COUNTS[shape])
    plan.add_argument("--max-depth", type=int, default=DEFAULT_MAX_DEPTH)
    accept = commands.add_parser("accept", help="read a probe summary against deadlines")
    accept.add_argument("summary", type=Path)
    accept.add_argument(
        "--deadlines-ms",
        type=_parse_deadlines,
        default={},
        help="served deadline per shape, e.g. worker_page=85,pivot_probe=35",
    )
    accept.add_argument("--cpu-allocation", type=float)
    for field, default in asdict(Tolerances()).items():
        accept.add_argument(f"--{field.replace('_', '-')}", type=type(default), default=default)
    accept.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "plan":
            if args.output.exists():
                raise ProbeError(f"refusing to overwrite {args.output}")
            counts = {shape: getattr(args, f"{shape}s") for shape in SHAPES}
            data = generate_plan(
                args.fixture, seed=args.seed, counts=counts, max_depth=args.max_depth
            )
            args.output.write_bytes(data)
            print(hashlib.sha256(data).hexdigest())
            return 0
        tolerances = Tolerances(**{f: getattr(args, f) for f in asdict(Tolerances())})
        result = acceptance(
            json.loads(args.summary.read_text()),
            args.deadlines_ms,
            tolerances=tolerances,
            cpu_allocation=args.cpu_allocation,
        )
        print(json.dumps(result, indent=2) if args.json else render_table(result))
        return 0
    except (ProbeError, replay.ReplayError, OSError, KeyError, duckdb.Error) as exc:
        print(f"replay_probe: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
