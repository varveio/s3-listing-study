"""Re-derive a release's generated files from its committed public files and reseal it.

The exporter needs the private ledger, which lives on one machine. Three kinds
of change do not: an edit to the handwritten `REPORT.md`, a chart-spec edit,
and a change to one of the exporter's pure projections (`summary.csv`, the
chart CSVs and SVGs, the manifest's fixture and file entries, the release-level
disclosures declared in the spec). This module redoes exactly those from
`attempts.jsonl`, `fixtures.json` and the specs, using the exporter's own
functions, then rewrites `manifest.json` and `checksums.sha256`.

It never touches `attempts.jsonl`, `fixtures.json`, `subjects.json` or
`REPORT.md`. A new row, a fixture's staged metadata, or a disclosure the
exporter computes from the ledger waits for the next export.

Usage:
    python -m benchmark.public_reseal --release-dir results/<release-id> \
        [--spec benchmark/publication/<release-id>.yaml] \
        [--charts benchmark/publication/<release-id>.charts.yaml]

The chart spec defaults to ``<release-id>.charts.yaml`` beside the release spec;
a release with none has its figures left as they are and draws no new ones.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from benchmark import public_export, public_render

GENERATED_HERE = ("summary.csv", "manifest.json", "checksums.sha256")


def reseal(release_dir: Path, *, spec_path: Path | None, charts_path: Path | None) -> list[str]:
    rows = [
        json.loads(line)
        for line in (release_dir / "attempts.jsonl").read_text().splitlines()
        if line.strip()
    ]
    fixtures = json.loads((release_dir / "fixtures.json").read_text())
    manifest = json.loads((release_dir / "manifest.json").read_text())
    release_id = public_export.canonical_release_id(
        manifest["release_id"], release_dir / "manifest.json"
    )
    if spec_path is None:
        spec_path = Path("benchmark/publication") / f"{release_id}.yaml"
    spec = public_export.load_release_spec(spec_path)
    if spec.release_id != release_id:
        raise public_export.ExportError(
            f"{spec_path} declares release {spec.release_id}; the directory is {release_id}"
        )
    public_export.refuse_frozen(release_id, spec, "reseal")
    if charts_path is None:
        charts_path = public_render.release_chart_spec(release_id, spec_path.parent)

    def destinations(directory: Path) -> list[Path]:
        return [
            directory,
            *(directory / name for name in (*GENERATED_HERE, "charts")),
            *(
                public_render.chart_paths(charts_path, directory / "charts")
                if charts_path is not None
                else []
            ),
        ]

    # The frozen-release guard sees the directory as written, as before; then it
    # is anchored once to its resolved parent, the final component left as is so
    # a link there is seen, and every later check and write uses that.
    public_export.refuse_frozen_destinations(destinations(release_dir), "reseal")
    release_dir = release_dir.parent.resolve() / release_dir.name
    chart_files = destinations(release_dir)[len(GENERATED_HERE) + 2 :]
    public_export.refuse_frozen_destinations(destinations(release_dir), "reseal")
    public_export.refuse_aliased_destinations(
        release_dir,
        [*(release_dir / name for name in (*GENERATED_HERE, "charts")), *chart_files],
        [],
    )
    # A figure no spec declares any more is not resealed into the release.
    public_export.refuse_unexpected_release_files(release_dir)
    public_export.refuse_undeclared_figures(charts_path, release_dir / "charts")
    # The ceiling the release was exported under governs its rates and figures.
    ceiling = manifest.get("claim_ceiling")
    if public_render.forbids_wall_time(ceiling):
        # The committed rows are checked against their closed shape before the
        # summary or any figure is derived from them.
        problems = public_export.no_wall_time_row_problems(rows)
        if problems:
            raise public_export.ExportError(
                f"{release_dir}/attempts.jsonl does not fit a no-wall-time release: "
                + "; ".join(problems[:5])
            )
        if charts_path is not None:
            public_render.refuse_wall_time_charts(charts_path)

    public_render.write_atomically(
        release_dir / "summary.csv",
        public_export.summary_csv(
            rows, fixtures, omit_rates=public_render.forbids_wall_time(ceiling)
        ).encode(),
    )
    if charts_path is not None:
        public_render.render_charts(
            charts_path,
            rows=rows,
            output_dir=release_dir / "charts",
            fixtures=fixtures,
            claim_ceiling=ceiling,
        )

    manifest["fixtures"] = [
        {"id": key, "sha256": value["manifest_sha256"], "object_count": value["object_count"]}
        for key, value in fixtures.items()
    ]
    # Release-level disclosures come from the spec, so they can be refreshed
    # here; the exporter's own (computed from the ledger) are kept as they are.
    declared = {entry["id"]: entry for entry in spec.disclosures}
    kept = [entry for entry in manifest.get("disclosures") or [] if entry["id"] not in declared]
    manifest["disclosures"] = [*kept, *spec.disclosures]

    sealed = sorted(
        (
            path
            for path in release_dir.rglob("*")
            if path.is_file() and path.name not in GENERATED_HERE[1:]
        ),
        key=lambda path: path.relative_to(release_dir).as_posix(),
    )
    manifest["files"] = [
        {
            "path": path.relative_to(release_dir).as_posix(),
            "sha256": public_export.sha256_hex(path.read_bytes()),
            "bytes": path.stat().st_size,
        }
        for path in sealed
    ]
    public_render.write_atomically(
        release_dir / "manifest.json", public_export.json_bytes(manifest)
    )
    with_manifest = sorted(
        [*sealed, release_dir / "manifest.json"],
        key=lambda path: path.relative_to(release_dir).as_posix(),
    )
    public_render.write_atomically(
        release_dir / "checksums.sha256",
        "".join(
            f"{public_export.sha256_hex(path.read_bytes())}  "
            f"{path.relative_to(release_dir).as_posix()}\n"
            for path in with_manifest
        ).encode(),
    )
    return [path.relative_to(release_dir).as_posix() for path in with_manifest]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Reseal one release from its public files.")
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--spec", type=Path, default=None)
    parser.add_argument(
        "--charts",
        type=Path,
        default=None,
        help="chart spec; default <release-id>.charts.yaml beside the release spec, if present",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        sealed = reseal(args.release_dir, spec_path=args.spec, charts_path=args.charts)
    except (
        OSError,
        ValueError,
        KeyError,
        public_export.ExportError,
        public_render.RenderError,
    ) as exc:
        print(f"public-reseal: {exc}", file=sys.stderr)
        return 1
    print(f"public-reseal: resealed {len(sealed)} file(s) under {args.release_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
