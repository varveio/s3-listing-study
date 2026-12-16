"""Run the glob-jsonl mode against the Go replay server, with no route out, and capture its packets.

Usage (from the repository root, inside its uv environment; needs docker and
passwordless sudo for nsenter and tcpdump):

    python tools/daft/receipts/observations-v0.7.26/replay/observe_replay.py \
        IMAGE KEYS_DIR OUT_DIR

IMAGE is the locally built toolbox stage holding the Daft subject. KEYS_DIR holds
the key lists ``adapter-modes/populate.py`` wrote; each becomes a one-part replay
fixture through the harness's own generator (``benchmark.replay_fixture``), and
one more, ``daft-tree``, is generated here. Each fixture is served by the
approved Go replay image (``APPROVED_GO_REPLAY_IMAGES`` in
``benchmark/src/benchmark/replay.py``), sorted, with the FourCast screen's
deadlines, on a docker network created ``--internal`` (no route off the host).

Every Daft container joins the network namespace of one holder container on
that network, and tcpdump runs in that namespace for the whole observation, so
the capture holds every packet any Daft run sent or received, DNS included. The
endpoint is the server's IP address, so a correct run needs no name lookup at
all. A last, separate capture is the control: ``import daft`` with the telemetry
opt-out unset, to show what the capture sees when Daft does try to reach out.

The server's /metrics is read before and after each case; the differences
give the requests by shape and by HTTP status class.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import daftobs

from benchmark.replay import APPROVED_GO_REPLAY_IMAGES
from benchmark.replay_fixture import (
    fixture_manifest,
    generate_parquet,
    seekparquet_identity,
)

REPLAY_DIGEST = next(iter(APPROVED_GO_REPLAY_IMAGES))
REPLAY_IMAGE = f"ghcr.io/varveio/swath-replay@{REPLAY_DIGEST}"
NETWORK = "daft-obs-replay"
HOLDER = "daft-obs-netns"
LATENCY = "worker_page=85ms,pivot_probe=35ms,structure_probe=37ms"
PORT, METRICS_PORT = 9000, 9090

FIXTURE_SQL = """
SELECT encode(key) AS key, size::BIGINT AS size,
       TIMESTAMP '2026-01-01 00:00:00' AS last_modified, md5(key) AS etag,
       'STANDARD'::VARCHAR AS storage_class, NULL::VARCHAR AS version_id,
       NULL::BOOLEAN AS is_latest, NULL::BOOLEAN AS is_delete_marker,
       NULL::VARCHAR AS owner_id, NULL::VARCHAR AS owner_display_name,
       NULL::VARCHAR AS checksum_algorithm, NULL::VARCHAR AS checksum_type,
       'OBJECT'::VARCHAR AS row_type
FROM read_json('{path}', format = 'newline_delimited',
               columns = {{'key': 'VARCHAR', 'size': 'BIGINT'}})
ORDER BY encode(key)
"""

# fixture -> (bucket the server exposes, key list)
FIXTURES = {
    "awkward": "daft-awkward",
    "wide": "daft-wide",
    "tree": "daft-tree",
    "double-slash": "daft-double-slash",
    "lead-slash": "daft-lead-slash",
    "ctrl-byte": "daft-ctrl-byte",
}

# (case, fixture, bucket asked for, prefix, config, timeout_s)
CASES = (
    ("awkward", "awkward", "daft-awkward", "", {}, 120),
    ("awkward-concurrency-2", "awkward", "daft-awkward", "", {"concurrency": 2}, 120),
    ("awkward-signed", "awkward", "daft-awkward", "", {}, 120),
    ("prefix-spark", "awkward", "daft-awkward", "spark/", {}, 120),
    ("prefix-option-shaped", "awkward", "daft-awkward", "-a/", {}, 120),
    ("prefix-empty-scope", "awkward", "daft-awkward", "nothing-here/", {}, 120),
    ("missing-bucket", "awkward", "daft-no-such-bucket", "", {}, 120),
    ("wide", "wide", "daft-wide", "", {}, 120),
    ("tree", "tree", "daft-tree", "", {}, 180),
    ("tree-concurrency-32", "tree", "daft-tree", "", {"concurrency": 32}, 180),
    ("ctrl-byte", "ctrl-byte", "daft-ctrl-byte", "", {}, 300),
    ("double-slash", "double-slash", "daft-double-slash", "", {}, 60),
    ("lead-slash", "lead-slash", "daft-lead-slash", "", {}, 60),
)
SIGNED = {"awkward-signed"}
CREDENTIALS = {"AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test"}


def tree_keys(path: Path) -> None:
    """32,000 keys under 40 top-level prefixes of three shapes.

    t00-t19: three sub-prefixes of 300 keys; t20-t29: forty sub-prefixes of five
    keys (more than the fan-out threshold 1,024/40 leaves each child); t30-t39:
    1,200 keys with no sub-prefix.
    """
    rows = []
    for top in range(40):
        if top < 20:
            rows += [(f"t{top:02d}/s{s}/k{k:04d}", 100 + k) for s in range(3) for k in range(300)]
        elif top < 30:
            rows += [(f"t{top:02d}/s{s:02d}/k{k}", 7) for s in range(40) for k in range(5)]
        else:
            rows += [(f"t{top:02d}/k{k:05d}", 3) for k in range(1200)]
    rows.sort(key=lambda kv: kv[0].encode())
    path.write_text("".join(json.dumps({"key": k, "size": s}) + "\n" for k, s in rows))


def sh(*command: str, check: bool = True) -> str:
    return subprocess.run(command, check=check, capture_output=True, text=True).stdout.strip()


def metrics(ip: str) -> dict[str, float]:
    with urllib.request.urlopen(f"http://{ip}:{METRICS_PORT}/metrics", timeout=10) as response:
        meters = json.load(response)["meters"]
    found: dict[str, float] = {}
    for meter in meters:
        name, tags = meter["name"], meter.get("tags", {})
        if name == "swath.replay.request.latency":
            found[f"shape:{tags['shape']}"] = float(meter["count"])
        elif name == "swath.replay.protocol.http.requests":
            found[f"status:{tags['status_class']}"] = float(meter["count"])
        elif name in ("swath.replay.http.requests", "swath.replay.http.errors"):
            found[name.rsplit(".", 1)[-1]] = float(meter["count"])
    return found


def wait_healthy(ip: str) -> None:
    for _ in range(120):
        try:
            with urllib.request.urlopen(f"http://{ip}:{METRICS_PORT}/healthz", timeout=2):
                return
        except OSError:
            time.sleep(0.5)
    raise SystemExit(f"replay server at {ip} did not become healthy")


def start_server(name: str, bucket: str, fixture: Path) -> str:
    container = f"daft-obs-replay-{name}"
    sh(
        "docker", "run", "-d", "--name", container, "--network", NETWORK,
        "-v", f"{fixture}:/fixture:ro", REPLAY_IMAGE, "serve",
        "--fixture", "/fixture", "--bucket", bucket,
        "--host", "0.0.0.0", "--port", str(PORT), "--metrics-port", str(METRICS_PORT),
        "--serving-mode", "sorted", "--inject-latency", LATENCY, "--latency-scale", "1.0",
        "--max-concurrent-requests", "4096", "--parquet-connections", "64",
    )  # fmt: skip
    template = f'{{{{(index .NetworkSettings.Networks "{NETWORK}").IPAddress}}}}'
    ip = sh("docker", "inspect", "-f", template, container)
    wait_healthy(ip)
    return ip


def capture(pid: str, pcap: Path) -> subprocess.Popen[bytes]:
    process = subprocess.Popen(
        ["sudo", "nsenter", "-t", pid, "-n", "tcpdump", "-i", "any", "-n", "-U", "-w", str(pcap)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    time.sleep(2)
    return process


def stop_capture(process: subprocess.Popen[bytes]) -> None:
    subprocess.run(["sudo", "pkill", "-INT", "-P", str(process.pid)], check=False)
    process.wait(timeout=30)


def _dns_question(payload: bytes) -> str | None:
    """The first question of a DNS query, as ``name TYPE``; None for anything else."""
    if len(payload) < 17 or payload[2] & 0x80 or int.from_bytes(payload[4:6], "big") < 1:
        return None
    labels, offset = [], 12
    while offset < len(payload) and payload[offset]:
        length = payload[offset]
        labels.append(payload[offset + 1 : offset + 1 + length].decode("ascii", "replace"))
        offset += 1 + length
    qtype = int.from_bytes(payload[offset + 1 : offset + 3], "big")
    return f"{'.'.join(labels)} {({1: 'A', 28: 'AAAA'}).get(qtype, qtype)}"


def _ipv6(packet: bytes) -> tuple[str, bytes | None]:
    """A flow label for one IPv6 packet, and its UDP payload if it carries one.

    Decodes the fixed header only: next header, source and destination. An
    ICMPv6 packet is labelled with its type (133-136 are neighbour discovery,
    143 multicast listener reports); a link-local source (fe80::/10) or the
    unspecified source (::) and a multicast destination (ff00::/8) are named.
    """
    import ipaddress

    next_header, offset = packet[6], 40
    if next_header == 0:  # hop-by-hop options, as multicast listener reports carry
        next_header, offset = packet[40], 40 + (packet[41] + 1) * 8
    source = ipaddress.IPv6Address(packet[8:24])
    destination = ipaddress.IPv6Address(packet[24:40])
    scope_source = (
        "link-local"
        if source.is_link_local
        else "unspecified"
        if source.is_unspecified
        else str(source)
    )
    scope_destination = "multicast" if destination.is_multicast else str(destination)
    if next_header == 58:
        return f"ipv6 icmpv6 type {packet[offset]} {scope_source} -> {scope_destination}", None
    if next_header == 17:
        return f"ipv6 udp {source} -> {destination}", packet[offset + 8 :]
    return f"ipv6 next-header {next_header} {scope_source} -> {scope_destination}", None


def summarize_pcap(pcap: Path, servers: set[str]) -> dict[str, object]:
    """Every packet's flow, and every DNS question, read from a LINUX_SLL2 pcap.

    An IPv4 flow is ``proto ip <-> ip:port`` with the lower of the two ports,
    which is the service side for every flow here; IPv6 packets are decoded by
    ``_ipv6``; ARP is counted. DNS questions are read from any UDP payload over
    IPv4 or IPv6, whatever its port (Docker's resolver at 127.0.0.11 answers on
    53 but is reached through a high port after its NAT).
    """
    data = pcap.read_bytes()
    if int.from_bytes(data[20:24], "little") != 276:
        raise SystemExit(f"{pcap}: expected a LINUX_SLL2 capture (tcpdump -i any)")
    flows: Counter[str] = Counter()
    dns: Counter[str] = Counter()
    offset = 24
    while offset + 16 <= len(data):
        captured = int.from_bytes(data[offset + 8 : offset + 12], "little")
        frame = data[offset + 16 : offset + 16 + captured]
        offset += 16 + captured
        ethertype, packet = int.from_bytes(frame[0:2], "big"), frame[20:]
        if ethertype == 0x86DD:
            label, payload = _ipv6(packet)
            flows[label] += 1
            question = _dns_question(payload) if payload else None
            if question:
                dns[question] += 1
            continue
        if ethertype != 0x0800:
            flows[{0x0806: "ARP"}.get(ethertype, hex(ethertype))] += 1
            continue
        header = (packet[0] & 0x0F) * 4
        proto = {6: "tcp", 17: "udp"}.get(packet[9], str(packet[9]))
        source, destination = ".".join(map(str, packet[12:16])), ".".join(map(str, packet[16:20]))
        ports = (
            int.from_bytes(packet[header : header + 2], "big"),
            int.from_bytes(packet[header + 2 : header + 4], "big"),
        )
        a, b = sorted((source, destination))
        flows[f"{proto} {a} <-> {b}:{min(ports)}"] += 1
        if proto == "udp":
            question = _dns_question(packet[header + 8 :])
            if question:
                dns[question] += 1
    off_server = {
        flow: count
        for flow, count in flows.items()
        if not any(f" {host}:" in flow or f" {host} <->" in flow for host in servers)
        and not flow.startswith("ipv6 icmpv6")
        and flow != "ARP"
    }
    return {
        "packets": sum(flows.values()),
        "flows": dict(sorted(flows.items())),
        "packets_not_to_or_from_a_replay_server_besides_arp_and_icmpv6": off_server,
        "dns_questions": dict(sorted(dns.items())),
    }


def main(image: str, keys_dir: str, out_dir: str) -> int:
    out = Path(out_dir).resolve()
    out.mkdir(parents=True)
    keys = Path(keys_dir).resolve()
    tree_keys(keys / "daft-tree.keys.jsonl")
    if sh("docker", "network", "inspect", "-f", "{{.Internal}}", NETWORK, check=False) != "true":
        sh("docker", "network", "create", "--internal", NETWORK)
    summary: dict[str, object] = {
        "image": image,
        "image_id": sh("docker", "image", "inspect", "-f", "{{.Id}}", image),
        "replay_image": REPLAY_IMAGE,
        "network": {"name": NETWORK, "internal": True},
        "latency": LATENCY,
        "fixtures": {},
    }
    fixtures: dict[str, Path] = {}
    for name, bucket in FIXTURES.items():
        capture_dir = out / "fixtures" / name / "capture"
        dataset = out / "fixtures" / name / "dataset"
        query = out / "fixtures" / f"{name}.sql"
        query.parent.mkdir(parents=True, exist_ok=True)
        query.write_text(FIXTURE_SQL.format(path=keys / f"{bucket}.keys.jsonl"))
        generate_parquet(query, capture_dir / "part-00000.parquet")
        dataset.parent.chmod(0o777)
        # The Go server serves only a stamped sorted dataset: its own
        # sort-fixture turns the capture into one (SeekParquet).
        sorted_line = sh(
            "docker", "run", "--rm", "--network", "none", "--user", f"{os.getuid()}:{os.getgid()}",
            "-v", f"{capture_dir}:/in:ro", "-v", f"{dataset.parent}:/out", REPLAY_IMAGE,
            "sort-fixture", "--capture", "/in/part-00000.parquet", "--output", "/out/dataset",
        )  # fmt: skip
        summary["fixtures"][name] = {  # type: ignore[index]
            "bucket": bucket,
            "capture_parts": fixture_manifest(capture_dir)[1],
            "sort_fixture": sorted_line,
            "manifest_sha256": seekparquet_identity(dataset),
        }
        fixtures[name] = dataset
    # No DNS search domains: the namespace's resolver configuration names
    # nothing about the host (--dns-search=. writes no search line).
    sh("docker", "run", "-d", "--rm", "--name", HOLDER, "--network", NETWORK, "--read-only",
       "--dns-search=.", "--user", "10001:10001", "--entrypoint", "/bin/sleep", image,
       "infinity")  # fmt: skip
    servers: dict[str, str] = {}
    tcpdump: subprocess.Popen[bytes] | None = None
    try:
        pid = sh("docker", "inspect", "-f", "{{.State.Pid}}", HOLDER)
        tcpdump = capture(pid, out / "capture.pcap")
        for name, bucket in FIXTURES.items():
            servers[name] = start_server(name, bucket, fixtures[name])
        summary["servers"] = servers
        for case, fixture, bucket, prefix, config, timeout_s in CASES:
            ip = servers[fixture]
            argv, env = daftobs.compile_case(
                bucket, prefix=prefix, endpoint=f"http://{ip}:{PORT}", config=config,
                signed=case in SIGNED,
            )  # fmt: skip
            before = metrics(ip)
            facts = daftobs.run_case(
                case, image, out, argv, env,
                network=("--network", f"container:{HOLDER}"), timeout_s=timeout_s,
                credentials=CREDENTIALS if case in SIGNED else None,
            )  # fmt: skip
            facts["signed"] = case in SIGNED
            time.sleep(1)
            after = metrics(ip)
            facts["server_requests"] = {
                key: after.get(key, 0.0) - before.get(key, 0.0)
                for key in sorted(set(after) | set(before))
                if after.get(key, 0.0) != before.get(key, 0.0)
            }
            # A bucket the server does not expose holds nothing.
            expected = (
                daftobs.load_keys(keys / f"{bucket}.keys.jsonl")
                if bucket == FIXTURES[fixture]
                else []
            )
            if facts["product_present"] and facts["exit_code"] == 0:
                facts.update(daftobs.normalize_case(out / case, prefix, bucket, expected))
            summary[case] = {"fixture": fixture, "bucket": bucket, "prefix": prefix, **facts}
            print(case, facts["exit_code"], facts.get("normalized_rows"),
                  facts["server_requests"], file=sys.stderr)  # fmt: skip
        stop_capture(tcpdump)
        tcpdump = None
        summary["capture"] = summarize_pcap(out / "capture.pcap", set(servers.values()))
        # The control: import daft with the opt-out unset, in the same namespace.
        control = capture(pid, out / "control.pcap")
        done = subprocess.run(
            ["docker", "run", "--rm", "--network", f"container:{HOLDER}", "--user", "10001:10001",
             "--read-only", "-e", "HOME=/tmp", "--tmpfs", "/tmp", image,
             "/opt/daft-venv/bin/python", "-I", "-c",
             "import daft, time; print(daft.get_version()); time.sleep(8)"],
            capture_output=True, text=True, check=False,
        )  # fmt: skip
        stop_capture(control)
        resolv = sh("docker", "exec", HOLDER, "cat", "/etc/resolv.conf")
        summary["control"] = {
            "command": "import daft (telemetry opt-out unset), then sleep 8 s",
            "resolver_search_lines": [
                line for line in resolv.splitlines() if line.startswith(("search", "domain"))
            ],
            "exit_code": done.returncode,
            **summarize_pcap(out / "control.pcap", set(servers.values())),
        }
        for name in FIXTURES:
            logs = subprocess.run(
                ["docker", "logs", f"daft-obs-replay-{name}"], capture_output=True, text=True
            )
            (out / f"server-{name}.txt").write_text(logs.stdout + logs.stderr)
    finally:
        if tcpdump is not None:
            stop_capture(tcpdump)
        for name in FIXTURES:
            subprocess.run(["docker", "rm", "-f", f"daft-obs-replay-{name}"],
                           capture_output=True, check=False)  # fmt: skip
        subprocess.run(["docker", "stop", "-t", "1", HOLDER], capture_output=True, check=False)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


def resummarize(out_dir: str) -> int:
    """Re-read OUT_DIR's two captures with the current ``summarize_pcap``.

    ``python observe_replay.py --resummarize OUT_DIR`` rewrites only the parsed
    fields of ``capture`` and ``control`` in OUT_DIR/summary.json, from the
    pcaps the run wrote; nothing is re-run.
    """
    out = Path(out_dir).resolve()
    summary = json.loads((out / "summary.json").read_text())
    servers = set(summary["servers"].values())
    summary["capture"] = summarize_pcap(out / "capture.pcap", servers)
    summary["control"].update(summarize_pcap(out / "control.pcap", servers))
    (out / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    if sys.argv[1:2] == ["--resummarize"]:
        raise SystemExit(resummarize(sys.argv[2]))
    raise SystemExit(main(*sys.argv[1:4]))
