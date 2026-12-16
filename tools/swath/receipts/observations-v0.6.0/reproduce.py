"""Re-run the adapter-modes and prefix-scopes observations and compare outcomes.

Usage, from the repository root inside its uv environment, with boto3 for the
populate step:

    uv run --with boto3==1.40.76 python \
        tools/swath/receipts/observations-v0.6.0/reproduce.py IMAGE ENDPOINT OUT_DIR RECORD

Resolves IMAGE to its image ID, repopulates the bucket with the committed
``adapter-modes/populate.py``, records the digest of the key list it wrote
against the committed ``keys.jsonl``, runs the committed ``observe.py`` and
``prefix-scopes-2026-12-16/observe_prefixes.py`` exactly as their
``observation.md`` files state, and writes RECORD: the commands, the image ID,
the digests, and for every run whether its outcome equals the committed
summary's: argv, environment, exit code, row counts, keys and report outcome
for the nine listings, and the pipeline exits, report outcome and text
counters for the closed-reader run.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path("tools/swath/receipts/observations-v0.6.0")
BUCKET = "swath-adapter-fixture"
OUTCOME_FIELDS = (
    "argv",
    "env",
    "exit_code",
    "normalized_rows",
    "count_rows",
    "keys_equal_populated",
    "keys_equal_populated_under_prefix",
    "keys",
    "report_outcome",
)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(command: list[str]) -> None:
    print("+", " ".join(command), file=sys.stderr)
    subprocess.run(command, check=True)


def compare(committed: Path, fresh: Path) -> dict[str, object]:
    old, new = json.loads(committed.read_text()), json.loads(fresh.read_text())
    result: dict[str, object] = {}
    for name, facts in old.items():
        if isinstance(facts, dict) and "argv" in facts:
            differing = [
                field
                for field in OUTCOME_FIELDS
                if field in facts and facts.get(field) != new.get(name, {}).get(field)
            ]
            result[name] = "same outcome" if not differing else f"differs in {differing}"
        elif name == "closed-early" and isinstance(facts, dict):
            fields = ("stdout", "report_outcome", "report_output_text")
            differing = [field for field in fields if facts.get(field) != new[name].get(field)]
            result[name] = "same outcome" if not differing else f"differs in {differing}"
    return result


def main(image: str, endpoint: str, out_dir: str, record: str) -> int:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True)
    image_id = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{.Id}}", image],
        capture_output=True,
        check=True,
        text=True,
    ).stdout.strip()
    keys = out / "keys.jsonl"
    commands = [
        [
            sys.executable,
            str(HERE / "adapter-modes/populate.py"),
            endpoint,
            BUCKET,
            str(keys),
        ],
        [
            sys.executable,
            str(HERE / "adapter-modes/observe.py"),
            image,
            endpoint,
            BUCKET,
            str(keys),
            str(out / "adapter-modes"),
        ],
        [
            sys.executable,
            str(HERE / "prefix-scopes-2026-12-16/observe_prefixes.py"),
            image,
            endpoint,
            BUCKET,
            str(keys),
            str(out / "prefix-scopes"),
        ],
    ]
    for command in commands:
        run(command)
    committed_keys = HERE / "adapter-modes/keys.jsonl"
    document = {
        "image": image,
        "image_id": image_id,
        "endpoint": endpoint,
        "commands": [
            [Path(part).name if part.startswith(str(out)) else part for part in command[1:]]
            for command in commands
        ],
        "keys_sha256": sha256(keys),
        "committed_keys_sha256": sha256(committed_keys),
        "keys_identical": keys.read_bytes() == committed_keys.read_bytes(),
        "adapter-modes": compare(
            HERE / "adapter-modes/summary.json", out / "adapter-modes/summary.json"
        ),
        "prefix-scopes": compare(
            HERE / "prefix-scopes-2026-12-16/summary.json", out / "prefix-scopes/summary.json"
        ),
    }
    Path(record).write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:5]))
