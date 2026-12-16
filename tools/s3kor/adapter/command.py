#!/usr/bin/env python3
"""Compile s3kor listing parameters into exact in-image argv."""

from urllib.parse import quote

from benchmark.runtime.command_adapter import (
    CommandAdapterError,
    CommandRequest,
    Executable,
    Mode,
    command_adapter_main,
)

TOOL = "s3kor"
S3KOR = Executable(TOOL, ("/usr/local/bin/s3kor",))
EXECUTABLES = (S3KOR,)
SUPPORTS_UNSIGNED = False
"""No unsigned request path; it signs with the credential in the environment."""

FIELDS = ("key",)
"""Neither mode exposes size, etag, mtime or storage_class; `normalize.py`
emits every one of them as NULL for both modes."""

# No concurrency axis: `ls` drives aws-sdk-go-v2's `ListObjectsV2`/
# `ListObjectVersions` paginator, a single serial continuation chain --
# request concurrency is structurally 1, not a settable knob. Since v0.1.1 `ls`
# accepts `-c/--concurrent` (default 30), but on `ls` it only sizes the channel
# of fetched pages waiting for the printer (`list.go:244-248` @ f6531dc); it
# changes neither request concurrency nor the output format, so it is neither
# the reserved `concurrency` axis nor exposed as a capsule knob, and no argv
# here emits it. Absence is the declaration.
LISTING = "listing"
"""The logical name every mode here publishes its listing under."""

TEXT = {LISTING: "listing.txt"}
"""s3kor prints its listing and takes no output destination, so the worker lands
fd 1 in the declared file."""

MODES = {
    "list": Mode(
        product="text",
        fields=FIELDS,
        executable=S3KOR.name,
        artifacts=TEXT,
        product_artifact=LISTING,
    ),
    "list-versions": Mode(
        product="text",
        fields=FIELDS,
        executable=S3KOR.name,
        artifacts=TEXT,
        product_artifact=LISTING,
    ),
}


def _uri(request: CommandRequest) -> str:
    """The S3Uri argument, with the prefix spelled as URL path data.

    s3kor parses its argument with Go's `url.Parse` and lists under the decoded
    path (`list.go:206-208,267-276` @ f6531dc), so a literal `#` or `?` would end
    the path, `%2F` would decode to `/`, and a stray `%` would fail URL parsing.
    Percent-encoding every byte but `/` makes the decoded path the prefix exactly;
    a prefix of unreserved characters and `/` is rendered unchanged.
    """
    if not request.prefix:
        return f"s3://{request.bucket}"
    return f"s3://{request.bucket}/{quote(request.prefix, safe='/')}"


def _build_tail(request: CommandRequest) -> tuple[str, ...]:
    uri = _uri(request)
    if request.endpoint_url and request.mode == "list-versions":
        raise CommandAdapterError(
            f"{TOOL} mode {request.mode!r} requires ListObjectVersions, which the replay "
            "endpoint does not serve"
        )
    endpoint = ("--custom-endpoint-url", request.endpoint_url) if request.endpoint_url else ()
    if request.mode == "list":
        return "ls", "--region", request.region, *endpoint, uri
    if request.mode == "list-versions":
        return "ls", "--all-versions", "--region", request.region, *endpoint, uri
    raise CommandAdapterError(f"unknown mode: {request.mode}")


def build_command(request: CommandRequest) -> tuple[str, ...]:
    return *S3KOR.argv, *_build_tail(request)


if __name__ == "__main__":
    raise SystemExit(command_adapter_main(build_command, prog="s3kor command adapter"))
