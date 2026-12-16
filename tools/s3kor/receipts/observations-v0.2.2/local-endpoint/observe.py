"""Run the s3kor v0.2.2 image over a local moto endpoint and record each case."""

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

OUT = Path(sys.argv[1])
REPO = Path(sys.argv[2])
IMAGE = "s3kor-retarget:v0.2.2"
E = "http://127.0.0.1:5055"
BASE = ["/usr/local/bin/s3kor"]
DUMMY = {"AWS_ACCESS_KEY_ID": "testing", "AWS_SECRET_ACCESS_KEY": "testing"}
STARVED = {
    "AWS_ACCESS_KEY_ID": "",
    "AWS_SECRET_ACCESS_KEY": "",
    "AWS_SESSION_TOKEN": "",
    "AWS_SECURITY_TOKEN": "",
    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI": "",
    "AWS_CONTAINER_CREDENTIALS_FULL_URI": "",
    "AWS_CONTAINER_AUTHORIZATION_TOKEN": "",
    "AWS_ROLE_ARN": "",
    "AWS_SHARED_CREDENTIALS_FILE": "/nonexistent-by-harness",
    "AWS_CONFIG_FILE": "/nonexistent-by-harness",
    "AWS_WEB_IDENTITY_TOKEN_FILE": "/nonexistent-by-harness",
}
LIST = [*BASE, "ls", "--region", "us-east-1", "--custom-endpoint-url", E, "s3://s3kor-obs/p/"]
VERSIONS = [*BASE, "ls", "--all-versions", "--region", "us-east-1", "--custom-endpoint-url", E]
CASES = {
    "list": (LIST, DUMMY, "list"),
    "list-versions": ([*VERSIONS, "s3://s3kor-obs/p/"], DUMMY, "list-versions"),
    "list-c1": ([*LIST[:2], "-c", "1", *LIST[2:]], DUMMY, "list"),
    "list-c1000": ([*LIST[:2], "-c", "1000", *LIST[2:]], DUMMY, "list"),
    "list-no-credentials": (LIST, {}, None),
    "list-starved-env-endpoint": (LIST, STARVED, None),
    "list-starved-env-aws": (
        [*BASE, "ls", "--region", "us-east-1", "s3://noaa-normals-pds/normals-hourly/"],
        STARVED,
        None,
    ),
    "list-c0": ([*LIST[:2], "-c", "0", *LIST[2:]], DUMMY, None),
}
for i in range(2, 6):
    CASES[f"list-repeat-{i}"] = (LIST, DUMMY, "list")


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


OUT.mkdir(parents=True, exist_ok=True)
summary = {}
for name, (argv, env, mode) in CASES.items():
    cmd = ["docker", "run", "--rm", "--network", "host", "--user", "10001:10001"]
    cmd += ["-e", "AWS_EC2_METADATA_DISABLED=true", "-e", "HOME=/nonexistent", "-e", "TZ=UTC"]
    for k, v in env.items():
        cmd += ["-e", f"{k}={v}"]
    cmd += [IMAGE, *argv]
    t0 = time.monotonic()
    done = subprocess.run(cmd, capture_output=True)
    wall = time.monotonic() - t0
    rec = {
        "argv": argv,
        "env": {k: ("<dummy>" if v == "testing" else v) for k, v in env.items()},
        "exit": done.returncode,
        "wall_s": round(wall, 2),
        "stdout_bytes": len(done.stdout),
        "stdout_sha256": sha(done.stdout),
        "stdout_lines": done.stdout.count(b"\n"),
        "stderr": done.stderr.decode(errors="replace"),
    }
    if mode:
        norm = subprocess.run(
            ["uv", "run", "python", "tools/s3kor/adapter/normalize.py", mode, "p/"],
            input=done.stdout,
            capture_output=True,
            cwd=REPO,
        )
        rows = norm.stdout.splitlines()
        keys = [r.split(b"\t", 1)[0] for r in rows]
        distinct = sorted(set(keys))
        rec.update(
            normalize_exit=norm.returncode,
            normalized_rows=len(rows),
            distinct_keys=len(distinct),
            keyset_sha256=sha(b"".join(k + b"\n" for k in distinct)),
            normalized_sha256=sha(norm.stdout),
            printed_order_is_sorted=keys == sorted(keys),
        )
    summary[name] = rec
    (OUT / f"{name}.stderr.txt").write_bytes(done.stderr)
    print(name, json.dumps({k: v for k, v in rec.items() if k not in ("argv", "env")}))
(OUT / "summary.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False) + "\n")
