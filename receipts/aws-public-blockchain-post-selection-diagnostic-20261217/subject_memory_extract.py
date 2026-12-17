"""Write the subject-memory extract for one group from local copies of its result.json files.

The receipt draft carries the server's memory (`evidence.replay.host_resources`)
but not the subject container's own cgroup figures, which the worker records in
each `result.json`: `execution.cgroup` (memory.current, memory.peak and
memory.events read before and after the run) and, with the replay host evidence
opted in, the subject's anonymous memory in every host sample
(`replay_evidence.host.samples[].subject_anon_bytes`). This copies those
fields, unchanged, with two derived figures: the largest sampled anonymous
figure and the number of samples it was taken over. Each copy's sha256 is recorded so it can be
checked against the grading extract's `result_sha256` for the same attempt.

Usage (from the repository root):

    D=receipts/aws-public-blockchain-post-selection-diagnostic-20261217
    python3 "$D/subject_memory_extract.py" --grading "$D/grading.json" \\
        --results <dir of result.json copies> --output "$D/subject_memory.json"
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--grading", required=True, type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    grading = json.loads(args.grading.read_text(encoding="utf-8"))
    attempts = []
    for row in grading["attempts"]:
        path = args.results / f"{row['attempt_id']}.result.json"
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != row["result_sha256"]:
            raise SystemExit(f"{path}: sha256 {digest} is not the extract's {row['result_sha256']}")
        result = json.loads(data)
        samples = ((result.get("replay_evidence") or {}).get("host") or {}).get("samples") or []
        anon = [
            s["subject_anon_bytes"] for s in samples if isinstance(s.get("subject_anon_bytes"), int)
        ]
        attempts.append(
            {
                "attempt_id": row["attempt_id"],
                "result_sha256": digest,
                "execution_cgroup": result["execution"]["cgroup"],
                "subject_anon_bytes_max": max(anon) if anon else None,
                "subject_anon_samples": len(anon),
            }
        )
    document = {
        "kind": "campaign-subject-memory-extract",
        "group_id": grading["group_id"],
        "attempts": attempts,
    }
    args.output.write_text(json.dumps(document, indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
