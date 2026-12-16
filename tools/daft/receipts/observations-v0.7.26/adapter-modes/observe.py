"""Run the glob-jsonl mode end to end on a local emulator: command.py, launcher, normalize.py.

Usage (from the repository root, inside its uv environment):

    python tools/daft/receipts/observations-v0.7.26/adapter-modes/observe.py \
        IMAGE ENDPOINT KEYS_DIR OUT_DIR

IMAGE is the locally built toolbox stage holding /opt/daft-venv and
/opt/daft/daft_list.py. ENDPOINT is an S3-compatible endpoint reachable from the
host network, populated by populate.py; KEYS_DIR holds the key lists populate.py
wrote. Every case's argv and environment are compiled by the harness's own
loader, the container gets the worker's base environment, a read-only root
filesystem and fresh host directories at /sink, /home/s3study and /tmp, and its
sink is normalised and counted by the harness's own entry points. OUT_DIR gets
one directory per case and summary.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import daftobs

CREDENTIALS = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}

# (case, bucket, prefix, signed, config, timeout_s); INHERITED adds environment
CASES = (
    ("awkward", "daft-awkward", "", False, {}, 120),
    ("awkward-signed", "daft-awkward", "", True, {}, 120),
    ("awkward-concurrency-1", "daft-awkward", "", False, {"concurrency": 1}, 120),
    ("prefix-spark", "daft-awkward", "spark/", False, {}, 120),
    ("prefix-option-shaped", "daft-awkward", "-a/", False, {}, 120),
    ("prefix-empty-scope", "daft-awkward", "nothing-here/", False, {}, 120),
    ("wide", "daft-wide", "", False, {}, 120),
    ("ctrl-byte", "daft-ctrl-byte", "", False, {}, 300),
    ("missing-bucket", "daft-no-such-bucket", "", False, {}, 120),
    ("double-slash", "daft-double-slash", "", False, {}, 60),
    ("lead-slash", "daft-lead-slash", "", False, {}, 60),
    ("empty-prefix-head-found", "daft-head-shadow", "p/", False, {}, 120),
    ("missing-bucket-daft-log-error", "daft-no-such-bucket", "", False, {}, 120),
)
INHERITED = {"missing-bucket-daft-log-error": {"DAFT_LOG": "error"}}


def main(image: str, endpoint: str, keys_dir: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    keys = Path(keys_dir)
    summary: dict[str, object] = {"image": image, "endpoint": endpoint}
    for name, bucket, prefix, signed, config, timeout_s in CASES:
        argv, env = daftobs.compile_case(
            bucket, prefix=prefix, endpoint=endpoint, signed=signed, config=config
        )
        facts = daftobs.run_case(
            name,
            image,
            out,
            argv,
            env,
            network=("--network", "host"),
            credentials=CREDENTIALS if signed else None,
            timeout_s=timeout_s,
            inherited=INHERITED.get(name),
        )
        key_list = keys / f"{bucket}.keys.jsonl"
        expected = daftobs.load_keys(key_list) if key_list.exists() else []
        if facts["product_present"] and facts["exit_code"] == 0:
            facts.update(daftobs.normalize_case(out / name, prefix, bucket, expected))
        summary[name] = {"bucket": bucket, "prefix": prefix, "signed": signed, **facts}
        print(name, facts["exit_code"], facts.get("normalized_rows"), file=sys.stderr)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:5]))
