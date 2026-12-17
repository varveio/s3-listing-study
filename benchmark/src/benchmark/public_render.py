"""Render a release's committed figures as deterministic, self-contained SVG.

A chart is an argument, so the selection behind it belongs in a committed file
rather than in the plotting code: a release's chart spec,
`benchmark/publication/<release-id>.charts.yaml` beside its release spec, names,
per chart, which rows it draws, by what rule, against which metric, and with
what caption. A release with no chart spec publishes no figures. (The 2026-09
release's spec keeps its original name, `charts.yaml`; it is frozen at its tag.)
This module only draws what the spec selects, and writes the exact rows it drew
beside each figure as CSV so a reader can check the picture against the data
without re-running anything.

No JavaScript, no web fonts, no external assets: an SVG committed to a
repository has to render the same in a browser, in a diff and in ten years.

Usage:
    python -m benchmark.public_render --release-dir results/<release>
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import os
import re
import sys
import tempfile
import textwrap
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import yaml

from benchmark import plan as bench
from benchmark.contract import LineageError, implementation
from benchmark.report import MEASUREMENT_REFUSED
from benchmark.verify import check_worker_record

SPEC_VERSION = 1
PUBLICATION_DIR = Path("benchmark/publication")
CHART_SPEC_SUFFIX = ".charts.yaml"
# A chart id names two files beside each other; it may not name a path.
CHART_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")

PALETTE = ("#2f6f9f", "#b4643c", "#4f8a5b", "#7a5ea8", "#9a8232", "#8a5060")
FAILED_FILL = "#b03a3a"
INK = "#1c1c1c"
MUTED = "#5c5c5c"
GRID = "#d8d8d8"
PAPER = "#ffffff"
FONT = "font-family=\"'DejaVu Sans','Helvetica Neue',Helvetica,Arial,sans-serif\""


class RenderError(RuntimeError):
    """A chart spec cannot be drawn from the rows it selects."""


def value_at(row: Mapping[str, Any], path: str, fixtures: Mapping[str, Any]) -> Any:
    """Read one dotted field, plus the release-level joins a chart may name."""
    if path.startswith("fixture.") and path.split(".", 1)[1] not in (row.get("fixture") or {}):
        fixture = row.get("fixture") or {}
        current: Any = fixtures.get(str(fixture.get("id"))) or {}
        for part in path.split(".")[1:]:
            if not isinstance(current, Mapping):
                return None
            current = current.get(part)
        return current
    current = row
    for part in path.split("."):
        if not isinstance(current, Mapping):
            return None
        current = current.get(part)
    return current


def matches(row: Mapping[str, Any], where: Mapping[str, Any], fixtures: Mapping[str, Any]) -> bool:
    for path, expected in where.items():
        actual = value_at(row, path, fixtures)
        if isinstance(expected, list):
            if actual not in expected:
                return False
        elif actual != expected:
            return False
    return True


def refuse_lineage_mix(chart: Mapping[str, Any], rows: Sequence[Mapping[str, Any]]) -> None:
    """One tool name, one implementation per figure, decided by each row's tool slice.

    A tool id can outlive an implementation (``RETIRED_CAPSULES``), and a figure
    that drew or picked across that boundary would set two different programs
    side by side under one label. Checked before any pick, for every selection
    rule, on whatever committed release the renderer is pointed at.
    """
    lineages: dict[str, set[str]] = {}
    for row in rows:
        name = str(row["tool"]["name"])
        try:
            capsule = implementation(name, row["tool"].get("tool_slice_sha256"))
        except LineageError as exc:
            raise RenderError(f"chart {chart['id']}: {row['attempt_id']}: {exc}") from None
        lineages.setdefault(name, set()).add(capsule)
    mixed = sorted(name for name, seen in lineages.items() if len(seen) > 1)
    if mixed:
        raise RenderError(
            f"chart {chart['id']}: selects {', '.join(mixed)} rows from more than one "
            "implementation (by tool slice); split the figure or narrow its selection"
        )


def succeeded(row: Mapping[str, Any]) -> bool:
    """Whether a public row records a successful listing.

    The provider's state is not enough: a worker publishes a subject's crash or
    timeout and still exits 0. So the subject must have exited 0 inside its
    deadline, and the worker's record must be clean by
    `verify.check_worker_record`, the definition the verifier and the campaign
    report apply. A public row does not carry `row_count_error` or
    `product_error`; a worker exit of 0 already says both were null
    (`measure.final_exit_code` exits nonzero for either).
    """
    outcome = row.get("outcome") or {}
    exit_code = outcome.get("subject_exit_code")
    record = {
        "exit_code": exit_code,
        "worker_exit_code": outcome.get("worker_exit_code"),
        "timed_out": outcome.get("timed_out"),
        "row_count": outcome.get("row_count"),
    }
    return bool(
        (row.get("state") or {}).get("provider") == "SUCCEEDED"
        and not isinstance(exit_code, bool)
        and exit_code == 0
        and outcome.get("timed_out") is False
        and check_worker_record(record, purpose=str(row["classification"]["purpose"])) is None
    )


def select(
    chart: Mapping[str, Any], rows: Sequence[Mapping[str, Any]], fixtures: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    """The rows one chart draws, in a stable order, by the spec's own rule."""
    selection = chart.get("select") or {}
    explicit = selection.get("attempt_ids")
    # A refused measurement is a recorded run, never a point in a figure.
    refused = {
        str(row["attempt_id"])
        for row in rows
        if row["classification"]["publication_status"] == MEASUREMENT_REFUSED
    }
    if explicit:
        by_id = {str(row["attempt_id"]): row for row in rows}
        missing = [attempt for attempt in explicit if attempt not in by_id]
        if missing:
            raise RenderError(f"chart {chart['id']}: no such attempt(s): {', '.join(missing)}")
        named = [attempt for attempt in explicit if attempt in refused]
        if named:
            raise RenderError(f"chart {chart['id']}: refused measurement(s): {', '.join(named)}")
        refuse_lineage_mix(chart, [by_id[attempt] for attempt in explicit])
        return [by_id[attempt] for attempt in explicit]
    chosen = [
        row
        for row in rows
        if str(row["attempt_id"]) not in refused
        and matches(row, selection.get("where") or {}, fixtures)
    ]
    refuse_lineage_mix(chart, chosen)
    rule = selection.get("pick", "all")
    if rule == "best-successful-wall-per-tool":
        best: dict[str, Mapping[str, Any]] = {}
        for row in chosen:
            wall = row["outcome"]["wall_seconds"]
            if not succeeded(row) or isinstance(wall, bool) or not isinstance(wall, (int, float)):
                continue
            key = str(row["tool"]["name"])
            if key not in best or wall < best[key]["outcome"]["wall_seconds"]:
                best[key] = row
        chosen = [best[key] for key in sorted(best)]
    elif rule != "all":
        raise RenderError(f"chart {chart['id']}: unknown selection rule {rule!r}")
    return sorted(chosen, key=lambda row: str(row["attempt_id"]))


def parse_template(template: str) -> list[tuple[str, str | None]]:
    """A label template as (literal text, field or None) pieces.

    The one parser the renderer draws with and the claim-ceiling check reads:
    a `{` opens a field that the next `}` closes. An unclosed `{`, a `}` with
    no `{`, a `{` inside a field, or an empty field name is refused.
    """
    pieces: list[tuple[str, str | None]] = []
    literal, field, inside = "", "", False
    for character in template:
        if not inside and character == "{":
            pieces.append((literal, None))
            literal, field, inside = "", "", True
        elif not inside and character == "}":
            raise RenderError(f"label template {template!r} closes a field it never opened")
        elif inside and character == "{":
            raise RenderError(f"label template {template!r} opens a field inside a field")
        elif inside and character == "}":
            if not field.strip():
                raise RenderError(f"label template {template!r} names an empty field")
            pieces.append(("", field))
            inside = False
        elif inside:
            field += character
        else:
            literal += character
    if inside:
        raise RenderError(f"label template {template!r} leaves a field unclosed")
    pieces.append((literal, None))
    return [piece for piece in pieces if piece != ("", None)]


def template_fields(template: str) -> list[str]:
    return [field for _literal, field in parse_template(template) if field is not None]


def label_for(row: Mapping[str, Any], template: str, fixtures: Mapping[str, Any]) -> str:
    """`{dotted.path}` substitution; a null renders as `-`, never as a blank."""
    out = ""
    for literal, field in parse_template(template):
        if field is None:
            out += literal
        else:
            value = value_at(row, field, fixtures)
            out += "-" if value is None else str(value)
    return out


def _nice_ceiling(value: float) -> float:
    if value <= 0:
        return 1.0
    step = 10.0 ** (len(str(int(value))) - 1)
    return step * (int(value / step) + 1)


def _text(x: float, y: float, body: str, *, size: float, fill: str, anchor: str = "start") -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" {FONT} font-size="{size:g}" fill="{fill}" '
        f'text-anchor="{anchor}">{escape(body)}</text>'
    )


def _frame(
    width: float,
    height: float,
    title: str,
    caption: str,
    body: str,
    caption_lines: Sequence[str] | None = None,
) -> str:
    """The SVG around a figure. ``caption_lines``, when given, draws the caption
    wrapped, one line under the other, the last 16 px above the bottom edge; a
    figure without a ``layout`` draws the single-line caption it always has."""
    if caption_lines is not None:
        first = height - 16 - CAPTION_LINE * (len(caption_lines) - 1)
        caption_svg = "\n".join(
            _text(24, first + CAPTION_LINE * index, line, size=11, fill=MUTED)
            for index, line in enumerate(caption_lines)
        )
    else:
        caption_svg = _text(24, height - 16, caption, size=11, fill=MUTED)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} {height:g}" '
        f'width="{width:g}" height="{height:g}" role="img" '
        f'aria-labelledby="chart-title chart-desc">\n'
        f'<title id="chart-title">{escape(title)}</title>\n'
        f'<desc id="chart-desc">{escape(caption)}</desc>\n'
        f'<rect width="{width:g}" height="{height:g}" fill="{PAPER}"/>\n'
        + _text(24, 34, title, size=16, fill=INK)
        + "\n"
        + body
        + "\n"
        + caption_svg
        + "\n</svg>\n"
    )


# A bar chart's optional `layout`: the width in px of the label column and of
# the annotation column beside the bars, and the caption's wrap width in
# characters. A figure without it is drawn exactly as before the key existed.
LAYOUT_KEYS = frozenset({"label_width", "annotation_width", "caption_chars"})
CAPTION_LINE = 15.0


def chart_layout(chart: Mapping[str, Any]) -> dict[str, int] | None:
    """The chart's `layout`, checked: a mapping of those keys to positive integers."""
    layout = chart.get("layout")
    if layout is None:
        return None
    if not isinstance(layout, Mapping) or not set(layout) <= LAYOUT_KEYS:
        raise RenderError(f"chart {chart.get('id')}: layout takes only {sorted(LAYOUT_KEYS)}")
    checked: dict[str, int] = {}
    for key, value in layout.items():
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise RenderError(f"chart {chart.get('id')}: layout.{key} must be a positive integer")
        checked[str(key)] = value
    return checked


def row_labels(chart: Mapping[str, Any]) -> dict[str, str]:
    """The chart's literal `row_labels`, attempt id to label, checked.

    A literal label replaces `series_label` for the attempt it names. It is
    prose, not a template: braces are refused, so it references no row field,
    and every key must be one of the chart's explicitly selected attempt ids.
    """
    labels = chart.get("row_labels")
    if labels is None:
        return {}
    selection = chart.get("select")
    explicit = set(selection.get("attempt_ids") or []) if isinstance(selection, Mapping) else set()
    if not isinstance(labels, Mapping):
        raise RenderError(f"chart {chart.get('id')}: row_labels is not a mapping")
    for attempt, label in labels.items():
        if attempt not in explicit:
            raise RenderError(
                f"chart {chart.get('id')}: row_labels names {attempt!r}, which "
                "select.attempt_ids does not list"
            )
        if not isinstance(label, str) or "{" in label or "}" in label:
            raise RenderError(
                f"chart {chart.get('id')}: row_labels[{attempt!r}] must be a string without braces"
            )
    return {str(attempt): str(label) for attempt, label in labels.items()}


def _bar_value(value: float, layout: Mapping[str, int] | None) -> str:
    if layout is not None and float(value).is_integer():
        return f"{int(value):,}"
    return f"{float(value):g}"


def render_bars(
    chart: Mapping[str, Any],
    selected: Sequence[Mapping[str, Any]],
    fixtures: Mapping[str, Any],
) -> str:
    metric = str(chart["metric"])
    values = [value_at(row, metric, fixtures) for row in selected]
    numeric = [float(value) for value in values if isinstance(value, (int, float))]
    if not numeric:
        raise RenderError(f"chart {chart['id']}: no numeric values to draw")
    top = _nice_ceiling(max(numeric))
    layout = chart_layout(chart)
    literal = row_labels(chart)
    left, right, head, foot = 210.0, 60.0, 62.0, 74.0
    band, gap = 34.0, 16.0
    caption_lines: list[str] | None = None
    if layout is not None:
        left = float(layout.get("label_width", 200)) + 10.0
        right = float(layout.get("annotation_width", 60))
        if "caption_chars" in layout:
            caption_lines = textwrap.wrap(
                " ".join(str(chart["caption"]).split()), width=layout["caption_chars"]
            )
            foot += CAPTION_LINE * (len(caption_lines) - 1)
    height = head + foot + len(selected) * (band + gap)
    width = 900.0 if layout is None else left + 630.0 + right
    plot = width - left - right
    parts = []
    # `colour_by`, when set, gives every bar the colour of its row's value of
    # one field, with a legend under the title; without it the palette cycles
    # by row, as it always has.
    colour_of: dict[str, str] = {}
    colour_by = chart.get("colour_by")
    if colour_by is not None:
        for row in selected:
            key = str(value_at(row, str(colour_by), fixtures))
            if key not in colour_of:
                if len(colour_of) == len(PALETTE):
                    raise RenderError(
                        f"chart {chart['id']}: colour_by {colour_by!r} has more values than "
                        f"the {len(PALETTE)} colours of the palette"
                    )
                colour_of[key] = PALETTE[len(colour_of)]
        x = 24.0
        for key, colour in colour_of.items():
            parts.append(
                f'<rect x="{x:.1f}" y="{head - 21:.1f}" width="10" height="10" fill="{colour}"/>'
            )
            parts.append(_text(x + 15, head - 12, key, size=11, fill=MUTED))
            x += 15 + 7.0 * len(key) + 24
    for index in range(5):
        x = left + plot * index / 4
        parts.append(
            f'<line x1="{x:.1f}" y1="{head:.1f}" x2="{x:.1f}" y2="{height - foot:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        tick = top * index / 4
        parts.append(
            _text(
                x,
                height - foot + 16,
                f"{tick:g}" if layout is None else _bar_value(tick, layout),
                size=10,
                fill=MUTED,
                anchor="middle",
            )
        )
    for index, (row, value) in enumerate(zip(selected, values, strict=True)):
        y = head + index * (band + gap)
        failed = not isinstance(value, (int, float))
        length = 0.0 if failed else plot * float(value) / top
        colour = (
            colour_of[str(value_at(row, str(colour_by), fixtures))]
            if colour_by is not None
            else PALETTE[index % len(PALETTE)]
        )
        # A missing value is drawn as no bar at all, never as a stub that reads
        # like a small measured one.
        if not failed:
            parts.append(
                f'<rect x="{left:.1f}" y="{y:.1f}" width="{max(length, 2.0):.1f}" '
                f'height="{band:.1f}" fill="{colour}"/>'
            )
        attempt = str(row.get("attempt_id"))
        parts.append(
            _text(
                left - 10,
                y + band * 0.62,
                literal[attempt]
                if attempt in literal
                else label_for(row, str(chart["series_label"]), fixtures),
                size=12,
                fill=INK,
                anchor="end",
            )
        )
        annotation = (
            label_for(row, str(chart.get("bar_label", "")), fixtures)
            if chart.get("bar_label")
            else ""
        )
        if failed:
            evidence = (row.get("state") or {}).get("evidence")
            shown = "no bound evidence" if evidence != "RESULT_BOUND" else "no value"
        else:
            shown = _bar_value(float(value), layout)
        parts.append(
            _text(
                left + max(length, 2.0) + 8,
                y + band * 0.62,
                f"{shown}  {annotation}".strip(),
                size=11,
                fill=MUTED,
            )
        )
    parts.append(
        _text(
            left + plot / 2,
            height - foot + 34,
            str(chart["axis_label"]),
            size=11,
            fill=MUTED,
            anchor="middle",
        )
    )
    return _frame(
        width,
        height,
        str(chart["title"]),
        str(chart["caption"]),
        "\n".join(parts),
        caption_lines,
    )


def render_scatter(
    chart: Mapping[str, Any],
    selected: Sequence[Mapping[str, Any]],
    fixtures: Mapping[str, Any],
) -> str:
    # `x` may name a list of paths: the first non-null wins. The one use is a
    # fixture count that is staged for some fixtures and only observed for
    # others; the spec's axis label must say so where it uses that.
    x_paths = [str(p) for p in (chart["x"] if isinstance(chart["x"], list) else [chart["x"]])]
    y_path = str(chart["y"])

    def x_of(row: Mapping[str, Any]) -> Any:
        for path in x_paths:
            value = value_at(row, path, fixtures)
            if value is not None:
                return value
        return None

    points = [(row, x_of(row), value_at(row, y_path, fixtures)) for row in selected]
    xs = [float(x) for _, x, _ in points if isinstance(x, (int, float))]
    ys = [float(y) for _, _, y in points if isinstance(y, (int, float))]
    if not xs or not ys:
        raise RenderError(f"chart {chart['id']}: no numeric points to draw")
    x_top, y_top = _nice_ceiling(max(xs)), _nice_ceiling(max(ys))
    left, right, head, foot = 96.0, 220.0, 62.0, 78.0
    width, height = 940.0, 470.0
    plot_w, plot_h = width - left - right, height - head - foot
    parts = [
        f'<rect x="{left:.1f}" y="{head:.1f}" width="{plot_w:.1f}" height="{plot_h:.1f}" '
        f'fill="none" stroke="{GRID}" stroke-width="1"/>'
    ]
    for index in range(5):
        x = left + plot_w * index / 4
        y = head + plot_h * index / 4
        parts.append(
            f'<line x1="{left:.1f}" y1="{y:.1f}" x2="{left + plot_w:.1f}" y2="{y:.1f}" '
            f'stroke="{GRID}" stroke-width="1"/>'
        )
        parts.append(
            _text(
                x,
                height - foot + 18,
                f"{x_top * index / 4:.3g}",
                size=10,
                fill=MUTED,
                anchor="middle",
            )
        )
        parts.append(
            _text(
                left - 8,
                head + plot_h - plot_h * index / 4 + 4,
                f"{y_top * index / 4:.3g}",
                size=10,
                fill=MUTED,
                anchor="end",
            )
        )
    tools = sorted({str(row["tool"]["name"]) for row, _, _ in points})
    colour = {name: PALETTE[index % len(PALETTE)] for index, name in enumerate(tools)}
    for row, x, y in points:
        failed = row["state"]["provider"] != "SUCCEEDED" or not isinstance(y, (int, float))
        if not isinstance(x, (int, float)):
            continue
        px = left + plot_w * float(x) / x_top
        py = head + plot_h - (plot_h * float(y) / y_top if isinstance(y, (int, float)) else 0.0)
        name = str(row["tool"]["name"])
        if failed:
            parts.append(
                f'<path d="M{px - 6:.1f},{py - 6:.1f} l12,12 M{px + 6:.1f},{py - 6:.1f} l-12,12" '
                f'stroke="{FAILED_FILL}" stroke-width="2.4" fill="none"/>'
            )
        else:
            parts.append(
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{colour[name]}" '
                f'fill-opacity="0.85"/>'
            )
    legend_x = left + plot_w + 26
    parts.append(_text(legend_x, head + 4, "tool", size=11, fill=INK))
    for index, name in enumerate(tools):
        y = head + 24 + index * 20
        parts.append(
            f'<circle cx="{legend_x + 6:.1f}" cy="{y - 4:.1f}" r="5" fill="{colour[name]}"/>'
        )
        parts.append(_text(legend_x + 20, y, name, size=11, fill=MUTED))
    y = head + 24 + len(tools) * 20
    parts.append(
        f'<path d="M{legend_x:.1f},{y - 9:.1f} l11,11 M{legend_x + 11:.1f},{y - 9:.1f} l-11,11" '
        f'stroke="{FAILED_FILL}" stroke-width="2.4" fill="none"/>'
    )
    parts.append(_text(legend_x + 20, y, "no accepted result", size=11, fill=MUTED))
    parts.append(
        _text(
            left + plot_w / 2,
            height - foot + 40,
            str(chart["x_label"]),
            size=11,
            fill=MUTED,
            anchor="middle",
        )
    )
    parts.append(_text(24, head - 14, str(chart["y_label"]), size=11, fill=MUTED))
    return _frame(width, height, str(chart["title"]), str(chart["caption"]), "\n".join(parts))


def chart_csv(
    chart: Mapping[str, Any], selected: Sequence[Mapping[str, Any]], fixtures: Mapping[str, Any]
) -> str:
    columns = list(chart["csv_columns"])
    if "attempt_id" not in columns:
        raise RenderError(f"chart {chart['id']}: csv_columns must cite attempt_id")
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for row in selected:
        writer.writerow(
            [
                "" if value_at(row, column, fixtures) is None else value_at(row, column, fixtures)
                for column in columns
            ]
        )
    return buffer.getvalue()


# Under `wall_time_comparison: false` a chart may reference these leaf fields and
# nothing else (benchmark/docs/publishing.md, "The claim ceiling"): identity and
# labels, counts, request counts, memory, CPU seconds, grades and statuses. No
# wall time, no rate, no parent mapping. A closed list, so a field the row
# schema gains later is refused until it is judged and added here.
NO_WALL_CHART_FIELDS = frozenset(
    {
        # identity and labels
        "attempt_id",
        "case_id",
        "group_id",
        "attempt",
        "tool.name",
        "tool.version",
        "tool.mode",
        "tool.product",
        "tool.concurrency",
        "target.bucket",
        "target.region",
        "target.prefix",
        "target.auth_role",
        "fixture.id",
        "machine.type",
        "machine.vcpus",
        "machine.memory_gb",
        "machine.container_memory_gb",
        "machine.subject_vcpus",
        # counts
        "outcome.row_count",
        "fixture.object_count",
        # request counts
        "replay.requests.before",
        "replay.requests.after",
        "replay.errors.before",
        "replay.errors.after",
        # memory
        "outcome.max_rss_kb",
        "outcome.max_rss_floor_kb",
        # CPU seconds
        "outcome.user_cpu_seconds",
        "outcome.system_cpu_seconds",
        # grades and statuses
        "classification.purpose",
        "classification.publication_status",
        "classification.capacity_status",
        "classification.replay_timing",
        "state.provider",
        "state.evidence",
        "outcome.subject_exit_code",
        "outcome.worker_exit_code",
        "outcome.timed_out",
        "replay.evidence_state",
        "replay.timing_state",
        "replay.server_implementation",
        "replay.serving_mode",
    }
)
# Leaves under a free map: a tool's own configuration knob, and one request shape.
NO_WALL_CHART_MAPS = ("tool.config.", "replay.requests_by_shape.")
_MAP_KEY = re.compile(r"[a-z][a-z0-9_]{0,39}")
# Every key a chart entry and its selection may carry; a template is a label.
CHART_KEYS = frozenset(
    {
        "id",
        "status",
        "kind",
        "title",
        "caption",
        "axis_label",
        "x_label",
        "y_label",
        "metric",
        "x",
        "y",
        "csv_columns",
        "series_label",
        "bar_label",
        "select",
        # Prose and geometry, never a row reference (row_labels refuses braces).
        "row_labels",
        "layout",
        # A field reference, checked like every other.
        "colour_by",
    }
)
SELECT_KEYS = frozenset({"attempt_ids", "pick", "where"})
TEMPLATE_KEYS = ("series_label", "bar_label")


def forbids_wall_time(claim_ceiling: Mapping[str, Any] | None) -> bool:
    """Whether a release's ceiling forbids comparing attempts by wall time."""
    return isinstance(claim_ceiling, Mapping) and claim_ceiling.get("wall_time_comparison") is False


def permitted_without_wall_time(path: object) -> bool:
    """Whether a chart may reference ``path`` under `wall_time_comparison: false`."""
    if not isinstance(path, str):
        return False
    if path in NO_WALL_CHART_FIELDS:
        return True
    return any(
        path.startswith(prefix) and _MAP_KEY.fullmatch(path[len(prefix) :]) is not None
        for prefix in NO_WALL_CHART_MAPS
    )


def chart_references(chart: Mapping[str, Any]) -> list[object]:
    """Every row field a chart entry plots, labels, selects by or lists."""
    references: list[object] = []
    for key in ("metric", "y", "colour_by"):
        if key in chart:
            references.append(chart[key])
    if "x" in chart:
        x = chart["x"]
        references.extend(x if isinstance(x, list) else [x])
    if "csv_columns" in chart:
        columns = chart["csv_columns"]
        references.extend(columns if isinstance(columns, list) else [columns])
    for key in TEMPLATE_KEYS:
        if key in chart:
            references.extend(template_fields(str(chart[key])))
    selection = chart.get("select")
    where = selection.get("where") if isinstance(selection, Mapping) else None
    if isinstance(where, Mapping):
        references.extend(where)
    return references


def no_wall_chart_problems(chart: Mapping[str, Any]) -> list[str]:
    """What a chart entry carries that a no-wall-time release may not draw."""
    problems = [f"unknown key {key!r}" for key in sorted(set(chart) - CHART_KEYS, key=str)]
    selection = chart.get("select")
    if selection is not None and not isinstance(selection, Mapping):
        problems.append("select is not a mapping")
    elif isinstance(selection, Mapping):
        problems.extend(
            f"unknown select key {key!r}" for key in sorted(set(selection) - SELECT_KEYS, key=str)
        )
        if selection.get("pick", "all") != "all":
            problems.append(f"select.pick {selection.get('pick')!r} (only 'all' orders nothing)")
        where = selection.get("where")
        if where is not None and not isinstance(where, Mapping):
            problems.append("select.where is not a mapping")
    problems.extend(
        f"references {reference!r}, which is not a permitted leaf field"
        for reference in chart_references(chart)
        if not permitted_without_wall_time(reference)
    )
    return problems


def refuse_wall_time_charts(spec_path: Path) -> None:
    """Refuse a chart spec a no-wall-time release may not draw, pending entries included."""
    for chart in load_spec(spec_path):
        problems = no_wall_chart_problems(chart)
        if problems:
            raise RenderError(
                f"chart {chart.get('id')}: this release's claim ceiling sets "
                f"wall_time_comparison: false, and the chart {'; '.join(problems)}"
            )


def write_atomically(path: Path, data: bytes) -> None:
    """Replace ``path`` with ``data`` by a rename in its own directory.

    The temporary file is created exclusively under an unpredictable name, and
    the rename replaces the directory entry, so a link left at ``path`` is
    replaced, never written through.
    """
    handle, pending = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(pending, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(pending)
        raise


def undeclared_figures(spec_path: Path | None, output_dir: Path) -> list[str]:
    """Files under ``output_dir`` that the spec's rendered charts do not account for."""
    if not output_dir.is_dir():
        return []
    declared = {
        f"{chart['id']}.{suffix}"
        for chart in (load_spec(spec_path) if spec_path is not None else [])
        if chart.get("status") == "rendered"
        for suffix in ("svg", "csv")
    }
    return sorted(
        path.relative_to(output_dir).as_posix()
        for path in output_dir.rglob("*")
        if path.is_file() and path.relative_to(output_dir).as_posix() not in declared
    )


def release_chart_spec(release_id: str, publication_dir: Path) -> Path | None:
    """The release's own chart spec, ``<release-id>.charts.yaml`` beside its
    release spec, or ``None``: a release that declares no charts draws none."""
    path = publication_dir / f"{release_id}{CHART_SPEC_SUFFIX}"
    return path if path.is_file() else None


def load_spec(path: Path) -> list[Mapping[str, Any]]:
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(document, dict) or document.get("spec_version") != SPEC_VERSION:
        raise RenderError(f"chart spec {path} is not a spec_version {SPEC_VERSION} mapping")
    return [dict(chart) for chart in document.get("charts") or []]


def chart_paths(spec_path: Path, output_dir: Path) -> list[Path]:
    """Every path drawing the spec's rendered charts would write, ids and layout validated.

    Every declared chart id must be one canonical path component, pending ones
    included. The chart directory and its files must be the release's own:
    a symlink there would put the files outside the release directory, which
    the exporter's own bookkeeping cannot describe, so it is refused here.
    Exposed so a writer can check chart destinations with everything else it is
    about to write, before it writes anything.
    """
    declared = load_spec(spec_path)
    for chart in declared:
        if not isinstance(chart.get("id"), str) or CHART_ID.fullmatch(chart["id"]) is None:
            raise RenderError(f"chart id {chart.get('id')!r} is not one canonical path component")
        for key in TEMPLATE_KEYS:
            if key in chart:
                try:
                    parse_template(str(chart[key]))
                except RenderError as exc:
                    raise RenderError(f"chart {chart['id']}: {key}: {exc}") from None
        chart_layout(chart)
        row_labels(chart)
    charts = [chart for chart in declared if chart.get("status") == "rendered"]
    files = [
        output_dir / f"{chart['id']}.{suffix}" for chart in charts for suffix in ("svg", "csv")
    ]
    # Looked up from the resolved release directory, keeping the final
    # component for lstat: a spelling such as `missing/../out` makes
    # is_symlink() on the path as written fail to see an existing link.
    anchored = output_dir.parent.resolve() / output_dir.name
    external = [
        path for path in (anchored, *(anchored / path.name for path in files)) if path.is_symlink()
    ]
    if external:
        raise RenderError(
            f"{external[0]} is a symlink; the charts directory and its files must be the "
            "release's own, not links to elsewhere"
        )
    return [
        output_dir,
        *(output_dir / f"{chart['id']}.{suffix}" for chart in charts for suffix in ("svg", "csv")),
    ]


def render_charts(
    spec_path: Path,
    *,
    rows: Sequence[Mapping[str, Any]],
    output_dir: Path,
    fixtures: Mapping[str, Any] | None = None,
    claim_ceiling: Mapping[str, Any] | None = None,
) -> list[Path]:
    """Draw every chart whose spec entry is `status: rendered`.

    Under a ceiling that forbids wall-time comparison, a spec with any chart
    over wall time or a rate is refused before anything is drawn.
    """
    fixtures = fixtures or {}
    if forbids_wall_time(claim_ceiling):
        refuse_wall_time_charts(spec_path)
    charts = [chart for chart in load_spec(spec_path) if chart.get("status") == "rendered"]
    hit = bench.frozen_destination(chart_paths(spec_path, output_dir))
    if hit is not None:
        raise RenderError(
            f"{hit[0]} resolves inside the frozen release {hit[1].release} (tag {hit[1].tag}); "
            "redraw it from a checkout of that tag"
        )
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for chart in charts:
        selected = select(chart, rows, fixtures)
        if not selected:
            raise RenderError(f"chart {chart['id']}: selected no rows")
        kind = chart.get("kind")
        if kind == "bars":
            svg = render_bars(chart, selected, fixtures)
        elif kind == "scatter":
            svg = render_scatter(chart, selected, fixtures)
        else:
            raise RenderError(f"chart {chart['id']}: unknown kind {kind!r}")
        svg_path = output_dir / f"{chart['id']}.svg"
        csv_path = output_dir / f"{chart['id']}.csv"
        write_atomically(svg_path, svg.encode())
        write_atomically(csv_path, chart_csv(chart, selected, fixtures).encode())
        written.extend((svg_path, csv_path))
    return written


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Render one release's committed charts.")
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument(
        "--charts",
        type=Path,
        default=None,
        help="chart spec; default benchmark/publication/<release-id>.charts.yaml if present",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        release_id = json.loads((args.release_dir / "manifest.json").read_text())["release_id"]
        # Validated before the frozen lookup: an older exporter accepted ids
        # such as "./<id>", which name a frozen release under another spelling.
        if not bench.is_canonical_release_id(release_id):
            raise RenderError(
                f"manifest release_id {release_id!r} is not one canonical path component"
            )
        frozen = bench.frozen_releases().get(str(release_id)) or bench.frozen_releases().get(
            args.release_dir.resolve().name
        )
        if frozen is not None:
            raise RenderError(
                f"release {frozen.release} is frozen at tag {frozen.tag}; redraw it from a "
                "checkout of that tag"
            )
        rows = [
            json.loads(line)
            for line in (args.release_dir / "attempts.jsonl").read_text().splitlines()
            if line
        ]
        fixtures = json.loads((args.release_dir / "fixtures.json").read_text())
        ceiling = json.loads((args.release_dir / "manifest.json").read_text()).get("claim_ceiling")
        if forbids_wall_time(ceiling):
            # The committed rows fit their closed shape before a figure uses them.
            from benchmark.public_export import no_wall_time_row_problems

            problems = no_wall_time_row_problems(rows)
            if problems:
                raise RenderError(
                    "attempts.jsonl does not fit a no-wall-time release: " + "; ".join(problems[:5])
                )
        charts = args.charts or release_chart_spec(str(release_id), PUBLICATION_DIR)
        if charts is None:
            print(f"public-render: release {release_id} declares no charts; nothing drawn")
            return 0
        written = render_charts(
            charts,
            rows=rows,
            output_dir=args.release_dir / "charts",
            fixtures=fixtures,
            claim_ceiling=ceiling,
        )
    except (OSError, RenderError, ValueError, KeyError, yaml.YAMLError) as exc:
        print(f"public-render: {exc}", file=sys.stderr)
        return 1
    print(f"public-render: wrote {len(written)} file(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
