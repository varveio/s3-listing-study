"""The replay probe's plan and its acceptance arithmetic.

The probe (``benchmark/probe``, a study-owned Go program) sends ListObjectsV2
requests of each shape the replay server prices and checks every answer
against a **plan**: the requests and what each answer must contain, derived
here from a fixture's own key listing with DuckDB and no Swath code, plus the
run's frozen design. Its client-side latencies are then read against the
served deadlines by :func:`acceptance`, a pure function whose tolerances are
parameters recorded in its output, and :func:`qualification_outcome` gives a
probe record its one outcome under the documented decision rule.

Acceptance is trusted to read every summary the probe binary can write,
including partial ones, into verdicts without raising. Its consistency checks
on a summary catch accidents, not a hand-edited summary; see
``docs/instrument.md`` § *What the probe is trusted to get right*.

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
from fractions import Fraction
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
# Stage sizing (see stage_seconds): a request is assumed to take up to this
# factor of its deadline, a stage must hold this multiple of the minimum
# observations of its rarest shape, and no stage is shorter than the floor or
# longer than the cap.
LATENCY_FACTOR = 1.25
OBSERVATION_MARGIN = 1.5
DEFAULT_FLOOR_S = 60.0
DEFAULT_MAX_STAGE_S = 900.0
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


def concurrency(run_design: Mapping[str, Any], load: str) -> int:
    """The workers a load runs: 1, half the target (rounded down), the target."""
    target = int(run_design["target_concurrency"])
    return {"serial": 1, "half": max(1, target // 2), "target": target}[load]


def stage_seconds(
    *,
    mix: Mapping[str, int],
    workers: int,
    deadlines_ms: Mapping[str, float],
    min_observations: int,
    latency_factor: float,
    margin: float,
    floor_s: float,
) -> float:
    """The measured length a stage needs to reach its minimum observations, with margin.

    A closed loop of ``workers`` sends requests that each take about
    ``latency_factor`` times their deadline, in the mix's proportions, so a
    shape of weight w in W arrives at ``workers / mean_time * w / W`` per
    second; the stage must hold ``margin * min_observations`` of its rarest
    shape. The length is rounded up to whole tens of seconds, at least
    ``floor_s``. The arithmetic is exact (rationals from the decimal values
    as written), so a length that is exactly a multiple of ten seconds is not
    rounded past it.
    """

    def exact(value: float) -> Fraction:
        return Fraction(str(value))

    weights = {shape: weight for shape, weight in mix.items() if weight}
    total = sum(weights.values())
    # Seconds per request on average, and the stage length the rarest shape
    # needs: margin * minimum / (workers / mean * w / total).
    mean_s = (
        exact(latency_factor)
        * sum(w * exact(deadlines_ms[s]) for s, w in weights.items())
        / total
        / 1000
    )
    needed = max(
        exact(margin) * min_observations * mean_s * total / (workers * w) for w in weights.values()
    )
    return max(floor_s, 10.0 * math.ceil(needed / 10))


def design(
    *,
    target_concurrency: int,
    deadlines_ms: Mapping[str, float],
    warmup_s: float,
    start_stagger_ms: float,
    min_observations: int,
    mix: Mapping[str, int] = DEFAULT_MIX,
    floor_s: float = DEFAULT_FLOOR_S,
    max_stage_s: float = DEFAULT_MAX_STAGE_S,
    latency_factor: float = LATENCY_FACTOR,
    margin: float = OBSERVATION_MARGIN,
) -> dict[str, Any]:
    """The frozen run design a plan carries: phases, loads, sized durations, stagger, minima.

    Every phase runs at every load in :data:`LOADS`: one request at a time,
    half the target, the target. The phases are each shape alone and then the
    mixture. Each stage's measured length is sized from the served deadlines
    (:func:`stage_seconds`) so it can reach the minimum observations of every
    shape it sends; a design whose stage would need more than ``max_stage_s``
    is refused rather than generated.
    """
    if target_concurrency < 4:
        raise ProbeError("target_concurrency must be at least 4, so half differs from both")
    if set(deadlines_ms) != set(SHAPES) or min(deadlines_ms.values()) <= 0:
        raise ProbeError(f"deadlines_ms must give each of {SHAPES} a positive served deadline")
    if warmup_s <= 0 or start_stagger_ms < 0 or min_observations < 1 or floor_s <= 0:
        raise ProbeError("warmup_s, start_stagger_ms, min_observations or floor_s is out of range")
    if start_stagger_ms / 1000 >= warmup_s:
        raise ProbeError("start_stagger_ms must fit inside the warm-up")
    if set(mix) - set(SHAPES) or min(mix.values(), default=0) < 0 or not any(mix.values()):
        raise ProbeError(f"mix must weight some of {SHAPES}")
    mixes: dict[str, dict[str, int]] = {shape: {shape: 1} for shape in SHAPES}
    mixes["mixed"] = {shape: mix[shape] for shape in SHAPES if mix.get(shape)}
    phases = [{"name": name, "mix": phase_mix} for name, phase_mix in mixes.items()]
    run_design: dict[str, Any] = {"target_concurrency": target_concurrency}
    durations: dict[str, dict[str, float]] = {}
    for name, phase_mix in mixes.items():
        durations[name] = {}
        for load in LOADS:
            seconds = stage_seconds(
                mix=phase_mix,
                workers=concurrency(run_design, load),
                deadlines_ms=deadlines_ms,
                min_observations=min_observations,
                latency_factor=latency_factor,
                margin=margin,
                floor_s=floor_s,
            )
            if seconds > max_stage_s:
                raise ProbeError(
                    f"phase {name} at load {load} needs {seconds:.0f} s to reach "
                    f"{min_observations} observations of every shape, over {max_stage_s:.0f} s"
                )
            durations[name][load] = seconds
    if start_stagger_ms / 1000 >= min(min(loads.values()) for loads in durations.values()):
        # Every worker then starts inside the warm-up and inside every
        # measured window, so the stagger adds no time to the run.
        raise ProbeError("start_stagger_ms must fit inside the shortest measured stage")
    return {
        "target_concurrency": target_concurrency,
        "phases": phases,
        "loads": list(LOADS),
        "warmup_s": warmup_s,
        "duration_s": durations,
        "start_stagger_ms": start_stagger_ms,
        "min_observations": min_observations,
        "connection_policy": CONNECTION_POLICY,
        "sized_for": {
            "deadlines_ms": {shape: deadlines_ms[shape] for shape in SHAPES},
            "latency_factor": latency_factor,
            "observation_margin": margin,
            "floor_s": floor_s,
        },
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
    try:
        header = json.loads(head)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProbeError(f"plan header is not JSON: {exc}") from None
    if not isinstance(header, dict) or header.get("schema") != PLAN_SCHEMA:
        raise ProbeError(f"plan header is not a {PLAN_SCHEMA} object")
    run_design = header.get("design")
    if (
        not all(isinstance(header.get(k), str) for k in ("fixture_sha256", "fixture_layout"))
        or not isinstance(run_design, dict)
        or not isinstance(run_design.get("phases"), list)
        or not isinstance(run_design.get("duration_s"), dict)
        or not isinstance(run_design.get("sized_for"), dict)
    ):
        raise ProbeError("plan header lacks its fixture or its design")
    if hashlib.sha256(body).hexdigest() != header.get("body_sha256"):
        raise ProbeError("plan body does not match its header's body_sha256")
    return header


def check_plan_binding(header: Mapping[str, Any], config: replay.ReplayConfig) -> None:
    """Refuse a plan derived from another fixture, or sized for other deadlines, than the case's."""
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
    sized = header["design"]["sized_for"].get("deadlines_ms")
    if sized != served_deadlines_ms(config):
        raise ProbeError(
            f"plan stages were sized for deadlines {sized}, the case serves "
            f"{served_deadlines_ms(config) or 'none'}"
        )


def planned_seconds(run_design: Mapping[str, Any]) -> float:
    """The probe's planned run time, warm-ups included, drains and boundaries excluded."""
    warmups = len(run_design["phases"]) * len(run_design["loads"]) * float(run_design["warmup_s"])
    return warmups + sum(
        float(seconds) for loads in run_design["duration_s"].values() for seconds in loads.values()
    )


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


class Insufficient(Exception):
    """A row's evidence cannot be read or does not add up; its verdict is ``insufficient``."""


# What reading a summary can raise when the summary is partial or malformed:
# each is caught at a row (or summary) boundary and becomes a verdict.
EVIDENCE_ERRORS = (
    Insufficient,
    KeyError,
    TypeError,
    ValueError,
    AttributeError,
    ArithmeticError,
    IndexError,
    StopIteration,
)


def _number(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        raise Insufficient(f"{what} is missing or not a finite number")
    return float(value)


def _count(value: object, what: str) -> int:
    number = _number(value, what)
    if number < 0 or not number.is_integer():
        raise Insufficient(f"{what} is not a non-negative whole number")
    return int(number)


def _boundary_scrape(boundary: object, which: str) -> tuple[Mapping[str, Any], float, float]:
    """A boundary's metrics document as an observation, and when its scrape ran."""
    if not isinstance(boundary, Mapping):
        raise Insufficient(f"the {which} boundary is missing")
    server = boundary.get("server")
    if not isinstance(server, Mapping) or not isinstance(server.get("body"), Mapping):
        raise Insufficient(f"the server's {which} scrape is missing")
    return (
        {"metrics": server["body"]},
        _number(server.get("start_ns"), f"the {which} scrape's start"),
        _number(server.get("end_ns"), f"the {which} scrape's end"),
    )


def _server_view(stage: Mapping[str, Any], shape: str) -> dict[str, float]:
    """The server's own meters over the stage, from its two boundary scrapes.

    Nothing is in flight at either boundary, so the deltas hold this stage's
    requests and no others. The v0.6.0 server registers the HTTP request and
    error counters, the HTTP timer and every shape timer at startup
    (``internal/replay/server/server.go``), so each must be present once, finite
    and non-decreasing at both boundaries, and every count must change by a whole
    number. Its HTTP timer and HTTP request counter both record every answer
    it writes (``route.go`` ``write``), so their deltas must agree; a shape
    cannot overrun more often than it was served. Anything else is
    insufficient evidence, not zero.
    """
    before, _, _ = _boundary_scrape(stage.get("at_start"), "opening")
    after, _, _ = _boundary_scrape(stage.get("at_end"), "closing")

    def delta(
        name: str, kind: str, tags: Mapping[str, str], field: str, absent: bool = False
    ) -> float:
        value = replay._meter_delta(
            before, after, name=name, kind=kind, tags=tags, field=field, absent_is_zero=absent
        )
        if value is None:
            raise Insufficient(
                f"{name}{dict(tags) or ''} {field} is missing, repeated or decreasing"
            )
        return value

    def count(name: str, kind: str, tags: Mapping[str, str], absent: bool = False) -> int:
        return _count(delta(name, kind, tags, "count", absent), f"{name} count")

    shape_requests = count(SHAPE_TIMER, "timer", {"shape": shape})
    http_timed = count(HTTP_TIMER, "timer", {})
    http_requests = count(replay.REQUEST_COUNTER, "counter", {})
    overruns = count(replay.INJECT_OVERRUN_COUNTER, "counter", {"shape": shape}, absent=True)
    if http_timed != http_requests:
        raise Insufficient(f"the server timed {http_timed} answers and counted {http_requests}")
    if overruns > shape_requests:
        raise Insufficient(f"{overruns} overruns of {shape_requests} {shape} requests")
    if shape_requests == 0 or http_timed == 0:
        raise Insufficient(f"the server recorded no {shape} request in the stage")
    return {
        "shape_requests": shape_requests,
        "shape_mean_ms": delta(SHAPE_TIMER, "timer", {"shape": shape}, "sum_ms") / shape_requests,
        "http_timed": http_timed,
        "http_requests": http_requests,
        "http_mean_ms": delta(HTTP_TIMER, "timer", {}, "sum_ms") / http_timed,
        "http_errors": count(replay.ERROR_COUNTER, "counter", {}),
        "overruns": overruns,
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
        fields = rest.split()
        if len(fields) < 4 or not all(value.isdigit() for value in fields):
            return None
        values = [int(value) for value in fields]
        idle = values[3] + (values[4] if len(values) > 4 else 0)
        total += sum(values)
        busy += sum(values) - idle
        found.add(int(index))
    return (busy, total) if found == set(cpus) else None


def _client_cpu(stage: Mapping[str, Any], allocation: float) -> float:
    """The probe's CPU share of its allocation over the stage.

    The two readings must bracket the load and lie outside both scrapes: the
    opening one after the opening scrape and before the first send, the
    closing one after the drain and before the closing scrape. Its CPU seconds
    must not decrease. Unreadable CPU evidence is insufficient evidence, not a
    saturated client.
    """
    start, end = stage.get("at_start"), stage.get("at_end")
    if not isinstance(start, Mapping) or not isinstance(end, Mapping):
        raise Insufficient("a boundary's CPU reading is missing")
    t0 = _number(start.get("cpu_at_ns"), "the opening CPU time")
    t1 = _number(end.get("cpu_at_ns"), "the closing CPU time")
    c0 = _number(start.get("cpu_seconds"), "the opening CPU seconds")
    c1 = _number(end.get("cpu_seconds"), "the closing CPU seconds")
    first = _number(stage.get("start_ns"), "start_ns")
    drained = _number(stage.get("drained_ns"), "drained_ns")
    _, _, opened = _boundary_scrape(start, "opening")
    _, closing, _ = _boundary_scrape(end, "closing")
    if not (opened <= t0 <= first <= drained <= t1 <= closing):
        raise Insufficient("the CPU readings do not bracket the load outside the scrapes")
    if c1 < c0 or t1 <= t0:
        raise Insufficient("the probe's CPU counter decreased or its window is empty")
    return (c1 - c0) / ((t1 - t0) / 1e9 * allocation)


def _server_cpu(stage: Mapping[str, Any], server_cpus: Collection[int] | None) -> float | None:
    """The server cpuset's busy share over the stage, for diagnosis; ``None`` when unreadable."""
    if not server_cpus:
        return None
    start, end = stage.get("at_start") or {}, stage.get("at_end") or {}
    a, b = (
        _cpuset_busy(start.get("proc_stat"), server_cpus),
        _cpuset_busy(end.get("proc_stat"), server_cpus),
    )
    if a is None or b is None or b[1] <= a[1] or b[0] < a[0]:
        return None
    return (b[0] - a[0]) / (b[1] - a[1])


def _check_design(run_design: object) -> tuple[list[dict[str, Any]], int]:
    """The design's phases and minimum, or ``Insufficient`` for a design that cannot be read."""
    if not isinstance(run_design, Mapping):
        raise Insufficient("the summary carries no design")
    phases = run_design.get("phases")
    if not isinstance(phases, list) or not phases:
        raise Insufficient("the design has no phases")
    names: set[str] = set()
    for phase in phases:
        mix = phase.get("mix") if isinstance(phase, Mapping) else None
        name = phase.get("name") if isinstance(phase, Mapping) else None
        if not isinstance(name, str) or name in names:
            raise Insufficient(f"a phase name is missing or repeated: {name!r}")
        if (
            not isinstance(mix, Mapping)
            or set(mix) - set(SHAPES)
            or not all(
                isinstance(w, int) and not isinstance(w, bool) and w >= 0 for w in mix.values()
            )
            or not any(mix.values())
        ):
            raise Insufficient(f"phase {name} has no usable mix")
        names.add(name)
    if tuple(run_design.get("loads") or ()) != LOADS:
        raise Insufficient(f"the design's loads are not {LOADS}")
    if _count(run_design.get("target_concurrency"), "target_concurrency") < 4:
        raise Insufficient("the design's target concurrency is below 4")
    minimum = _count(run_design.get("min_observations"), "min_observations")
    if minimum < 1:
        raise Insufficient("the design's minimum observations is below 1")
    return phases, minimum


def _check_stage(stage: Mapping[str, Any], workers: int) -> None:
    """The stage's own totals must add up; these catch accidents, not forgery."""
    shapes, every, run = stage["shapes"], stage["all"], stage["run"]
    sent, after = stage["sent"], _count(stage["sent_after_stop"], "sent_after_stop")
    _count(stage["unsolicited_at_close"], "unsolicited_at_close")
    for field in ("count", "errors", "mismatches", "new_connections"):
        total = sum(_count(s[field], f"a shape's {field}") for s in shapes.values())
        if total != _count(every[field], f"all {field}"):
            raise Insufficient(f"the shapes' {field} add to {total}, all says {every[field]}")
        if _count(run[field], f"run {field}") < total:
            raise Insufficient(f"the run's {field} is below the measured window's")
    sent_total = sum(_count(n, "a sent count") for n in sent.values())
    if sent_total != run["count"] or run["count"] != every["count"] + after:
        raise Insufficient(
            f"sent {sent_total}, run {run['count']}, measured {every['count']} and "
            f"{after} after the window do not add up"
        )
    for shape, stats in shapes.items():
        if sent.get(shape, 0) < stats["count"]:
            raise Insufficient(f"more {shape} measured than sent")
        latency = stats.get("latency_ms")
        if latency is not None:
            points = [_number(latency.get(k), f"{shape} {k}") for k in LATENCY_ORDER]
            if points[0] < 0 or points != sorted(points):
                raise Insufficient(f"{shape} latency statistics are not ordered: {points}")
    achieved = _number(stage["achieved_mean_concurrency"], "achieved concurrency")
    if not 0 <= achieved <= workers * (1 + 1e-9):
        raise Insufficient(f"achieved concurrency {achieved} is outside 0..{workers}")


LATENCY_ORDER = ("min", "median", "p90", "p99", "max")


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

    - ``insufficient``: the stage is missing or does not run the design's
      concurrency, it holds fewer than the design's minimum observations of
      the shape, a latency statistic is missing or not finite, a mandatory
      server meter is missing, repeated or decreasing at a boundary or
      changes by a fractional count, the server's own counts disagree or do not reconcile with what
      the probe sent, the stage's totals do not add up, the probe's CPU
      readings are missing, decreasing or do not bracket the load, no deadline
      was injected for the shape, or the evidence is otherwise malformed;
    - ``void``: the probe's measured CPU use reached the limit, so its
      latencies measure the client;
    - ``fail``: a check failed;
    - ``pass``: every check passed.

    ``clean`` covers the whole stage, warm-up and requests sent after the
    measured window included: no transport, protocol or status error, no wrong
    answer, no reopened connection, no unsolicited bytes at close, no 5xx
    counted by the server. Latency statistics come from requests sent inside
    the window only. ``overall`` is ``pass`` only when every required row
    passes. Missing data never passes, and a partial, interrupted or malformed
    summary yields verdicts, never an exception. ``ratios`` reports each
    shape's median and p99 over its deadline at every load, for reading, with
    no category assigned.
    """
    result: dict[str, Any] = {
        "tolerances": asdict(tolerances),
        "deadlines_ms": dict(deadlines_ms),
        "rows": [],
        "ratios": {},
    }
    try:
        run_design = summary["plan"]["header"]["design"]
        phases, minimum = _check_design(run_design)
        allocation = _number(
            cpu_allocation if cpu_allocation is not None else summary["runtime"]["num_cpu"],
            "the CPU allocation",
        )
        if allocation <= 0:
            raise Insufficient("the CPU allocation is not positive")
        stages: dict[tuple[object, object], Mapping[str, Any]] = {}
        for stage in summary["stages"]:
            key = (stage["phase"], stage["load"])
            if key in stages:
                raise Insufficient(f"stage {key} appears twice")
            stages[key] = stage
    except EVIDENCE_ERRORS as exc:
        return {**result, "overall": "insufficient", "reasons": [f"unreadable summary: {exc!r}"]}
    result.update(min_observations=minimum, cpu_allocation=allocation)
    for phase in phases:
        for load in LOADS:
            for shape in SHAPES:
                if not phase["mix"].get(shape):
                    continue
                row: dict[str, Any] = {
                    "phase": phase["name"],
                    "load": load,
                    "shape": shape,
                    "deadline_ms": deadlines_ms.get(shape),
                }
                try:
                    row.update(
                        _row(
                            stages.get((phase["name"], load)),
                            shape,
                            deadlines_ms.get(shape),
                            concurrency(run_design, load),
                            tolerances,
                            minimum,
                            allocation,
                            server_cpus,
                        )
                    )
                except EVIDENCE_ERRORS as exc:
                    row.update(verdict="insufficient", reasons=[f"malformed evidence: {exc!r}"])
                result["rows"].append(row)
                ratios = result["ratios"].setdefault(f"{phase['name']}/{shape}", {})
                ratios[load] = {"median": row.get("median_ratio"), "p99": row.get("p99_ratio")}
    verdicts = {row["verdict"] for row in result["rows"]}
    if verdicts == {"pass"}:
        overall = "pass"
    else:
        overall = next((v for v in ("fail", "void") if v in verdicts), "insufficient")
    return {**result, "overall": overall}


def _row(
    stage: Mapping[str, Any] | None,
    shape: str,
    deadline: float | None,
    workers: int,
    tolerances: Tolerances,
    minimum: int,
    allocation: float,
    server_cpus: Collection[int] | None,
) -> dict[str, Any]:
    if stage is None:
        return {"verdict": "insufficient", "reasons": ["the stage is missing"]}
    stats = stage["shapes"].get(shape) or {}
    run, warmup = stage["run"], stage["warmup"]
    sent = stage["sent"]
    latency = stats.get("latency_ms") or {}
    median, p99 = latency.get("median"), latency.get("p99")
    count = int(stats.get("count") or 0)
    achieved = _number(stage.get("achieved_mean_concurrency"), "achieved concurrency")
    row: dict[str, Any] = {
        "count": count,
        "median_ms": median,
        "p99_ms": p99,
        "target_concurrency": workers,
        "achieved_mean_concurrency": achieved,
        "stage_errors": _count(run["errors"], "run errors")
        + _count(warmup["errors"], "warm-up errors"),
        "stage_mismatches": _count(run["mismatches"], "run mismatches")
        + _count(warmup["mismatches"], "warm-up mismatches"),
        "reopened_connections": _count(stage["reopened_connections"], "reopened connections"),
        "workers_without_warmup": _count(
            stage["workers_without_warmup"], "workers without warm-up"
        ),
        "workers_not_measured": _count(stage["workers_not_measured"], "workers not measured"),
        "unsolicited_at_close": stage["unsolicited_at_close"],
        "server_cpu_fraction": _server_cpu(stage, server_cpus),
    }
    reasons: list[str] = []

    def note(exc: BaseException) -> None:
        reasons.append(str(exc) if isinstance(exc, Insufficient) else repr(exc))

    try:
        _check_stage(stage, workers)
    except EVIDENCE_ERRORS as exc:
        note(exc)
    server: dict[str, float] | None = None
    try:
        server = _server_view(stage, shape)
    except EVIDENCE_ERRORS as exc:
        note(exc)
    row["server"] = server
    try:
        row["client_cpu_fraction"] = _client_cpu(stage, allocation)
    except EVIDENCE_ERRORS as exc:
        note(exc)
    if stage.get("concurrency") != workers:
        reasons.append(f"the stage ran {stage.get('concurrency')} workers, the design {workers}")
    if count < minimum:
        reasons.append(f"{count} observations, fewer than the plan's {minimum}")
    if not _finite(median, p99):
        reasons.append("latency statistics are missing or not finite")
    if not deadline:
        reasons.append("no deadline was injected for this shape")
    clean_run = row["stage_errors"] == 0 and row["stage_mismatches"] == 0
    # Every request of a clean stage was answered 200 and served its shape, so
    # the server's counts must equal what the probe sent.
    if (
        server is not None
        and clean_run
        and (
            server["shape_requests"] != sent.get(shape, 0)
            or server["http_requests"] != sum(sent.values())
        )
    ):
        reasons.append(
            f"the server counted {server['shape_requests']:.0f} {shape} and "
            f"{server['http_requests']:.0f} requests, the probe sent {sent.get(shape, 0)} "
            f"and {sum(sent.values())}"
        )
    checks: dict[str, bool | None] = {
        "clean": clean_run
        and row["reopened_connections"] == 0
        and row["unsolicited_at_close"] == 0
        and (server is None or server["http_errors"] == 0),
        # A worker that missed the warm-up or the measured run is a
        # concurrency shortfall, not a connection failure.
        "concurrency_reached": achieved >= tolerances.min_concurrency * workers
        and row["workers_without_warmup"] == 0
        and row["workers_not_measured"] == 0,
        "client_not_bound": None,
        "injection_seen": None,
        "median_within": None,
        "p99_within": None,
    }
    if deadline and _finite(median, p99):
        row["median_ratio"] = float(median) / deadline  # type: ignore[arg-type]
        row["p99_ratio"] = float(p99) / deadline  # type: ignore[arg-type]
        checks["injection_seen"] = row["median_ratio"] >= tolerances.median_low
        checks["median_within"] = (
            tolerances.median_low <= row["median_ratio"] <= tolerances.median_high
        )
        checks["p99_within"] = row["p99_ratio"] <= tolerances.p99_high
    if "client_cpu_fraction" in row:
        checks["client_not_bound"] = row["client_cpu_fraction"] < tolerances.max_client_cpu
    row["checks"] = checks
    if reasons:
        return {**row, "verdict": "insufficient", "reasons": reasons}
    if not checks["client_not_bound"]:
        share = row["client_cpu_fraction"]
        return {**row, "verdict": "void", "reasons": [f"the probe used {share:.0%} of its CPU"]}
    if all(checks.values()):
        return {**row, "verdict": "pass", "reasons": []}
    return {**row, "verdict": "fail", "reasons": [n for n, ok in checks.items() if ok is False]}


def _finite(*values: object) -> bool:
    return all(
        isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v) for v in values
    )


# The outcomes of one allocation's probe record, in the order they are
# tested; the first that applies is the outcome (docs/instrument.md § The
# decision rule for a qualification).
OUTCOMES = (
    "correctness_failure",
    "invalid_evidence",
    "client_saturation",
    "server_pressure",
    "latency_failure",
    "qualified",
)


LATENCY_CHECKS = ("concurrency_reached", "injection_seen", "median_within", "p99_within")


def _latency_only(row: Mapping[str, Any]) -> bool:
    """A failed row whose stage was clean and whose failure is latency or concurrency."""
    checks = row.get("checks") or {}
    return (
        row.get("verdict") == "fail"
        and checks.get("clean") is True
        and any(checks.get(name) is False for name in LATENCY_CHECKS)
    )


def _failed_requests(failures: object) -> int:
    """Errors and wrong answers the probe logged, from the record's own count of them."""
    if not isinstance(failures, Mapping):
        return 0
    return sum(
        int(failures.get(field) or 0)
        for field in ("errors", "mismatches")
        if _finite(failures.get(field))
    )


def _server_errors(evidence: object) -> int:
    """The server's 5xx count over the probe's interval, when both scrapes read it."""
    if not isinstance(evidence, Mapping):
        return 0
    before = replay.counter_value(evidence.get("before"), replay.ERROR_COUNTER)
    after = replay.counter_value(evidence.get("after"), replay.ERROR_COUNTER)
    if before is None or after is None or after < before:
        return 0
    return int(after - before)


def request_failures(requests_jsonl: Path) -> dict[str, Any]:
    """Count what the probe's per-request log records failing, partial runs included.

    Every line the probe wrote is read; a line it did not finish (an
    interrupted run) is counted as unreadable rather than guessed at.
    """
    counts: dict[str, Any] = {"requests": 0, "errors": 0, "mismatches": 0, "unreadable_lines": 0}
    kinds: dict[str, int] = {}
    try:
        with requests_jsonl.open("rb") as lines:
            for line in lines:
                try:
                    entry = json.loads(line)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    counts["unreadable_lines"] += 1
                    continue
                if not isinstance(entry, dict):
                    counts["unreadable_lines"] += 1
                    continue
                counts["requests"] += 1
                if entry.get("error"):
                    counts["errors"] += 1
                    kind = str(entry.get("error_kind"))
                    kinds[kind] = kinds.get(kind, 0) + 1
                elif entry.get("match") is not True:
                    counts["mismatches"] += 1
    except OSError:
        counts["unreadable_lines"] = None
    return {**counts, "error_kinds": kinds}


def read_summary(path: Path) -> Mapping[str, Any] | None:
    """A probe summary, or ``None`` when it is missing, cut short or not an object."""
    try:
        document = json.loads(path.read_bytes())
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    return document if isinstance(document, Mapping) else None


def qualification_outcome(record: Mapping[str, Any]) -> dict[str, Any]:
    """Exactly one outcome for a probe record, with every outcome that applies.

    - ``correctness_failure``: a row's ``clean`` check failed (a wrong answer,
      a protocol, transport or status error, a reopened connection, unsolicited
      bytes, a 5xx), or, whatever acceptance says or whether it ran, the
      probe's request log records an error or a wrong answer, or the server's
      5xx counter rose over the probe's interval;
    - ``invalid_evidence``: the record is not complete, has replay refusals,
      its server grade is absent or neither ``TIMING_VALID``,
      ``PRESSURE_DEGRADED`` nor ``CAPACITY_FAILED``, its acceptance is absent,
      has no rows, or has an ``insufficient`` row;
    - ``client_saturation``: a ``void`` row (measured probe CPU at the limit);
    - ``server_pressure``: the server grade is ``PRESSURE_DEGRADED`` or
      ``CAPACITY_FAILED``;
    - ``latency_failure``: a ``fail`` row whose stage was clean and whose
      failed checks are latency or concurrency;
    - ``qualified``: none of these.
    """
    try:
        acceptance_result = record.get("acceptance")
        rows = (
            list(acceptance_result.get("rows") or [])
            if isinstance(acceptance_result, Mapping)
            else []
        )
        grade = (record.get("server_grade") or {}).get("state")
        verdicts = [row.get("verdict") for row in rows]
        applies = {
            # Rows, and also what holds when acceptance never ran: the
            # requests the probe logged and the server's own 5xx counter.
            "correctness_failure": any(
                (row.get("checks") or {}).get("clean") is False for row in rows
            )
            or _failed_requests(record.get("request_failures")) > 0
            or _server_errors(record.get("replay_evidence")) > 0,
            "invalid_evidence": record.get("outcome") != "complete"
            or bool(record.get("replay_refusals"))
            or grade not in (replay.TIMING_VALID, replay.PRESSURE_DEGRADED, replay.CAPACITY_FAILED)
            or not rows
            or "insufficient" in verdicts
            or any(v not in ("pass", "fail", "void", "insufficient") for v in verdicts),
            "client_saturation": "void" in verdicts,
            "server_pressure": grade in (replay.PRESSURE_DEGRADED, replay.CAPACITY_FAILED),
            "latency_failure": any(_latency_only(row) for row in rows),
        }
    except EVIDENCE_ERRORS as exc:
        return {"outcome": "invalid_evidence", "applies": ["invalid_evidence"], "error": repr(exc)}
    applying = [name for name in OUTCOMES[:-1] if applies[name]]
    return {"outcome": applying[0] if applying else "qualified", "applies": applying}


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
            f"{row.get('stage_errors') or 0:>4}{row.get('stage_mismatches') or 0:>4}"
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
        "--deadlines-ms",
        type=lambda v: _parse_mapping(v, SHAPES, float),
        required=True,
        help="the case's served deadline per shape, which sizes every stage",
    )
    plan.add_argument("--floor-s", type=float, default=DEFAULT_FLOOR_S)
    plan.add_argument("--max-stage-s", type=float, default=DEFAULT_MAX_STAGE_S)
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
                deadlines_ms=args.deadlines_ms,
                floor_s=args.floor_s,
                max_stage_s=args.max_stage_s,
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
        document = read_summary(args.summary)
        result = acceptance(
            document if document is not None else {},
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
