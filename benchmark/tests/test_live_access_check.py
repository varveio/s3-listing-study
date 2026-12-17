from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import parse_qsl, quote, unquote, urlsplit
from xml.sax.saxutils import escape as xml_escape

import pytest

from benchmark import batch_client, live_access_check
from benchmark.contract import CREDENTIAL_ENV_VAR
from benchmark.live_access_check import (
    MAX_REQUESTS,
    RECORD_NAME,
    USER_AGENT,
    AccessCheckError,
    Checker,
    Credential,
    Response,
    Target,
)
from tests.test_campaign import AUTH_SECRET, REPLAY_CANARY, SUITE, image_set_document

ROOT = Path(__file__).resolve().parents[2]
LIVE_PLAN = ROOT / "benchmark/plans/campaigns/fourcast-live-only/noaa-nws-fourcastnetgfs-pds.yaml"
NOW = datetime(2026, 12, 17, 12, 34, 56, tzinfo=UTC)
# Made-up values: nothing here is, or is shaped like, a real credential.
ACCESS_KEY = "AKIDMADEUPFORTEST"
SECRET_KEY = "made/up+secret=key"
TOKEN = "made-up-session-token/+="
CREDENTIAL = Credential(ACCESS_KEY, SECRET_KEY)
PAYLOAD = f"AWS_ACCESS_KEY_ID={ACCESS_KEY}\nAWS_SECRET_ACCESS_KEY={SECRET_KEY}\n"
OBJECTS = [
    ("gfs/2026/a.grib2", 10, '"etag-a"'),
    ("gfs/2026/b.grib2", 20, '"etag-b"'),
    ("gfs/2026/c d+e.grib2", 30, '"etag-c"'),
]


# ---------------------------------------------------------------------------
# A stub S3: lists OBJECTS, answers HEAD, and can be told to misbehave per check.


def listing_body(rows: list[tuple[str, int, str]], *, truncated: bool = False) -> bytes:
    contents = "".join(
        f"<Contents><Key>{quote(key, safe='/')}</Key><Size>{size}</Size>"
        f"<ETag>{xml_escape(etag, {chr(34): '&quot;'})}</ETag></Contents>"
        for key, size, etag in rows
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
        f"<Name>b</Name><EncodingType>url</EncodingType><KeyCount>{len(rows)}</KeyCount>"
        f"<IsTruncated>{'true' if truncated else 'false'}</IsTruncated>{contents}"
        "</ListBucketResult>"
    ).encode()


def error_body(code: str) -> bytes:
    # A real SignatureDoesNotMatch body echoes the access key id; the record
    # must take only the code from it.
    return (
        f"<Error><Code>{code}</Code><AWSAccessKeyId>{ACCESS_KEY}</AWSAccessKeyId>"
        "<StringToSign>AWS4-HMAC-SHA256 ...</StringToSign></Error>"
    ).encode()


Override = Callable[[str, bool], Response | Exception | None]


class FakeS3:
    """Answers the six requests from OBJECTS unless an override says otherwise."""

    def __init__(
        self,
        rows: list[tuple[str, int, str]] | None = None,
        *,
        truncated: bool = False,
        overrides: Mapping[tuple[str, bool], Response | Exception] | None = None,
    ) -> None:
        self.rows = OBJECTS if rows is None else rows
        self.truncated = truncated
        self.overrides = dict(overrides or {})
        self.sent: list[tuple[str, str, dict[str, str]]] = []

    def send(self, method: str, target: str, headers: Mapping[str, str]) -> Response:
        self.sent.append((method, target, dict(headers)))
        signed = "authorization" in headers
        kind = "list" if method == "GET" else "head"
        if method == "HEAD":
            key = unquote(urlsplit(target).path.lstrip("/"))
            kind = "head-existing" if key == self.rows[0][0] else "head-absent"
        override = self.overrides.get((kind, signed))
        if isinstance(override, Exception):
            raise override
        if override is not None:
            return override
        if method == "GET":
            return Response(200, None, None, listing_body(self.rows, truncated=self.truncated))
        found = [row for row in self.rows if row[0] == key]
        if not found:
            return Response(404, None, None, b"")
        return Response(200, str(found[0][1]), found[0][2], b"")


def check(fake: FakeS3, prefix: str = "gfs/") -> dict[str, Any]:
    checker = Checker(Target("example-bucket", "us-east-1"), prefix, CREDENTIAL, fake, lambda: NOW)
    return live_access_check.run_checks(checker)


def outcomes(result: Mapping[str, Any]) -> dict[str, str]:
    return {name: verdict["outcome"] for name, verdict in result["checks"].items()}


# ---------------------------------------------------------------------------
# Signing


def test_the_signer_reproduces_two_fixed_vectors() -> None:
    """Both vectors were cross-checked against botocore's S3SigV4Auth when this
    signer was written; the test needs no AWS library."""
    target = Target("example-bucket", "us-east-1")
    listing = live_access_check.sign(
        "GET",
        target.host,
        "/",
        [
            ("encoding-type", "url"),
            ("list-type", "2"),
            ("max-keys", "1000"),
            ("prefix", "gfs/2026 x+y/"),
        ],
        region="us-east-1",
        credential=Credential(ACCESS_KEY, SECRET_KEY, TOKEN),
        now=NOW,
    )
    assert listing["authorization"] == (
        f"AWS4-HMAC-SHA256 Credential={ACCESS_KEY}/20261217/us-east-1/s3/aws4_request, "
        "SignedHeaders=host;x-amz-content-sha256;x-amz-date;x-amz-security-token, "
        "Signature=e261bbfd746e82e79a2ed36eeb3045892c909599d7ac88c88ef4bc9938cf5aa3"
    )
    head = live_access_check.sign(
        "HEAD",
        target.host,
        target.path("gfs/2026/a b+c~d/é.grib2"),
        [],
        region="us-east-1",
        credential=CREDENTIAL,
        now=NOW,
    )
    assert head["authorization"].endswith(
        "SignedHeaders=host;x-amz-content-sha256;x-amz-date, "
        "Signature=c49f796b4f8fb8a7a89f08fe226017982cbca071d2faa7e41fdef02991608f2f"
    )


def test_the_credential_never_shows_in_its_repr() -> None:
    shown = repr(Credential(ACCESS_KEY, SECRET_KEY, TOKEN))
    assert ACCESS_KEY not in shown and SECRET_KEY not in shown and TOKEN not in shown


# ---------------------------------------------------------------------------
# The checks


def test_a_passing_check_sends_six_serial_requests_in_order() -> None:
    fake = FakeS3()
    result = check(fake)
    assert result["outcome"] == "pass"
    assert outcomes(result) == {
        "unsigned_listing": "pass",
        "signed_listing": "pass",
        "signed_head_existing": "pass",
        "signed_head_absent": "pass",
        "unsigned_head_existing": "recorded",
        "unsigned_head_absent": "recorded",
    }
    sent = [(r["check"], r["method"], r["signed"], r["status"]) for r in result["requests"]]
    assert sent == [
        ("unsigned_listing", "GET", False, 200),
        ("signed_listing", "GET", True, 200),
        ("signed_head_existing", "HEAD", True, 200),
        ("signed_head_absent", "HEAD", True, 404),
        ("unsigned_head_existing", "HEAD", False, 200),
        ("unsigned_head_absent", "HEAD", False, 404),
    ]
    assert result["request_count"] == len(fake.sent) == MAX_REQUESTS
    unsigned, signed = result["requests"][:2]
    assert unsigned["rows_sha256"] == signed["rows_sha256"]
    assert unsigned["key_count"] == 3 and unsigned["first_key"] == OBJECTS[0][0]
    assert result["requests"][2]["content_length"] == 10
    assert result["requests"][2]["etag"] == '"etag-a"'
    # Every request names the study; an unsigned one carries no signing header.
    for (_method, _target, headers), entry in zip(fake.sent, result["requests"], strict=True):
        assert headers["user-agent"] == USER_AGENT
        assert ("authorization" in headers) is entry["signed"]
        assert ("x-amz-date" in headers) is entry["signed"]


def test_the_listing_asks_for_one_first_page_of_the_prefix() -> None:
    fake = FakeS3()
    check(fake, prefix="gfs/2026 x/")
    target = urlsplit(fake.sent[0][1])
    assert target.path == "/"
    assert dict(parse_qsl(target.query, keep_blank_values=True)) == {
        "encoding-type": "url",
        "list-type": "2",
        "max-keys": "1000",
        "prefix": "gfs/2026 x/",
    }


FAILURES: list[tuple[str, dict[tuple[str, bool], Response | Exception], dict[str, str], str]] = [
    (
        "unsigned listing refused",
        {("list", False): Response(403, None, None, error_body("AccessDenied"))},
        {"unsigned_listing": "fail", "signed_listing": "fail"},
        "403 AccessDenied",
    ),
    (
        "signed listing refused",
        {("list", True): Response(403, None, None, error_body("SignatureDoesNotMatch"))},
        {"unsigned_listing": "pass", "signed_listing": "fail"},
        "403 SignatureDoesNotMatch",
    ),
    (
        "signed listing differs",
        {
            ("list", True): Response(
                200, None, None, listing_body([*OBJECTS[:2], (OBJECTS[2][0], 30, '"other"')])
            )
        },
        {"signed_listing": "fail"},
        "rows differ",
    ),
    (
        "signed listing unreadable",
        {("list", True): Response(200, None, None, b"<not-xml")},
        {"signed_listing": "fail"},
        "did not parse",
    ),
    (
        "signed HEAD on the object refused",
        {("head-existing", True): Response(403, None, None, b"")},
        {"signed_head_existing": "fail"},
        "403",
    ),
    (
        "signed HEAD on the object with another size",
        {("head-existing", True): Response(200, "11", '"etag-a"', b"")},
        {"signed_head_existing": "fail"},
        "size or ETag differs",
    ),
    (
        "signed HEAD on the object with another ETag",
        {("head-existing", True): Response(200, "10", '"etag-z"', b"")},
        {"signed_head_existing": "fail"},
        "size or ETag differs",
    ),
    (
        "signed HEAD on the absent key answered 403",
        {("head-absent", True): Response(403, None, None, b"")},
        {"signed_head_absent": "fail"},
        "403",
    ),
    (
        "signed HEAD on the absent key answered 200",
        {("head-absent", True): Response(200, "1", '"x"', b"")},
        {"signed_head_absent": "fail"},
        "expected 404",
    ),
    (
        "connection dropped",
        {("head-existing", True): ConnectionResetError("peer reset")},
        {"signed_head_existing": "fail"},
        "no response (ConnectionResetError)",
    ),
]


@pytest.mark.parametrize(
    ("overrides", "expected", "reason"),
    [failure[1:] for failure in FAILURES],
    ids=[failure[0] for failure in FAILURES],
)
def test_every_required_check_fails_as_a_recorded_outcome(
    overrides: dict[tuple[str, bool], Response | Exception],
    expected: dict[str, str],
    reason: str,
) -> None:
    result = check(FakeS3(overrides=overrides))
    assert result["outcome"] == "fail"
    for name, outcome in expected.items():
        assert outcomes(result)[name] == outcome
    failed = [v["reason"] for v in result["checks"].values() if v["outcome"] == "fail"]
    assert any(reason in text for text in failed), failed
    # Every request is still a recorded entry; none raised out of the check.
    assert len(result["requests"]) == MAX_REQUESTS
    assert ACCESS_KEY not in json.dumps(result)


def test_an_empty_prefix_fails_and_addresses_nothing() -> None:
    result = check(FakeS3(rows=[]))
    assert result["outcome"] == "fail"
    assert outcomes(result)["unsigned_listing"] == "fail"
    assert outcomes(result)["signed_head_existing"] == "not_run"
    assert [r["method"] for r in result["requests"]] == ["GET", "GET"]


def test_unsigned_heads_are_recorded_whatever_they_answer() -> None:
    result = check(
        FakeS3(
            overrides={
                ("head-existing", False): Response(403, None, None, b""),
                ("head-absent", False): Response(403, None, None, b""),
            }
        )
    )
    assert result["outcome"] == "pass"
    assert result["checks"]["unsigned_head_existing"] == {"outcome": "recorded", "reason": "403"}
    assert result["checks"]["unsigned_head_absent"] == {"outcome": "recorded", "reason": "403"}


# ---------------------------------------------------------------------------
# The absent key


def test_the_absent_key_is_derived_from_the_first_key_and_sorts_after_it() -> None:
    first = OBJECTS[0][0]
    derived = live_access_check.absent_key(first)
    assert derived == live_access_check.absent_key(first)
    assert derived.startswith(first + live_access_check.ABSENT_MARKER)
    assert derived.encode() > first.encode()
    assert derived != live_access_check.absent_key(OBJECTS[1][0])


@pytest.mark.parametrize(
    ("rows", "truncated", "proven"),
    [
        # Between the first and last keys of a truncated page, and not on it.
        (OBJECTS, True, True),
        # A complete page covers everything after its first key.
        (OBJECTS[:1], False, True),
        # A truncated page whose last key sorts before it proves nothing.
        (OBJECTS[:1], True, False),
    ],
)
def test_the_absent_key_is_shown_absent_only_by_the_page_itself(
    rows: list[tuple[str, int, str]], truncated: bool, proven: bool
) -> None:
    derived = live_access_check.absent_key(rows[0][0])
    assert live_access_check.shown_absent(derived, rows, truncated)[0] is proven


def test_a_derived_key_on_the_page_is_not_absent() -> None:
    derived = live_access_check.absent_key(OBJECTS[0][0])
    rows = [OBJECTS[0], (derived, 1, '"x"'), *OBJECTS[1:]]
    assert live_access_check.shown_absent(derived, rows, True) == (
        False,
        "the derived key is on the listed page",
    )


def test_an_unproven_absent_key_is_not_asked_for_and_the_check_fails() -> None:
    fake = FakeS3(rows=OBJECTS[:1], truncated=True)
    result = check(fake)
    assert result["outcome"] == "fail"
    assert outcomes(result)["signed_head_absent"] == "not_run"
    assert outcomes(result)["unsigned_head_absent"] == "not_run"
    assert result["absent_key"]["shown_absent"] is False
    assert len(fake.sent) == 4


# ---------------------------------------------------------------------------
# The record


def test_the_record_withholds_a_credential_value_or_pattern() -> None:
    clean = {"schema": live_access_check.RECORD_SCHEMA, "outcome": "pass", "bucket": "b"}
    assert live_access_check.redacted(clean, CREDENTIAL) == clean
    for leak in (SECRET_KEY, ACCESS_KEY, "AKIA" + "Z" * 16):
        withheld = live_access_check.redacted({**clean, "note": leak}, CREDENTIAL)
        assert withheld["outcome"] == "withheld"
        assert leak not in json.dumps(withheld)


def run_args(
    tmp_path: Path, *, endpoint: str | None = None, metadata: Mapping[str, str] | None = None
) -> list[str]:
    path = tmp_path / "image-metadata.json"
    path.write_text(
        json.dumps(metadata or {"harness_revision": "d" * 40, "toolbox_manifest_sha256": "9" * 64})
    )
    return [
        "run",
        *("--job-name", "s3-listing-study-access-20261217-123456"),
        *("--plan", "benchmark/plans/campaigns/fourcast-live-only/x.yaml"),
        *("--plan-sha256", "5" * 64),
        *("--bucket", "example-bucket"),
        *("--prefix", "gfs/"),
        *("--region", "us-east-1"),
        *("--auth-role", "public-read"),
        *("--toolbox-digest", "sha256:" + "a" * 64),
        *("--expect-harness-revision", "d" * 40),
        *("--expect-toolbox-manifest-sha256", "9" * 64),
        *("--expect-source-sha256", live_access_check.source_sha256()),
        *("--destination", str(tmp_path / "out")),
        *("--image-metadata", str(path)),
        *(("--endpoint", endpoint) if endpoint else ()),
    ]


def read_record(tmp_path: Path) -> dict[str, Any]:
    record: dict[str, Any] = json.loads((tmp_path / "out" / RECORD_NAME).read_text())
    return record


def test_a_run_writes_a_record_without_credential_or_headers(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeS3(overrides={("list", True): Response(403, None, None, error_body("Denied"))})
    args = live_access_check.parse_args(run_args(tmp_path))
    code = live_access_check.run(args, environ={CREDENTIAL_ENV_VAR: PAYLOAD}, transport=fake)
    assert code == 1
    text = (tmp_path / "out" / RECORD_NAME).read_text()
    record = json.loads(text)
    assert record["schema"] == live_access_check.RECORD_SCHEMA
    assert record["measurement"] is False and record["outcome"] == "fail"
    assert record["auth_role"] == "public-read"
    assert record["requests"][1]["error_code"] == "Denied"
    for forbidden in (ACCESS_KEY, SECRET_KEY, "authorization", "x-amz-date", "Signature="):
        assert forbidden not in text
        assert forbidden not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("environ", "metadata", "source", "reason"),
    [
        ({}, None, None, CREDENTIAL_ENV_VAR),
        ({CREDENTIAL_ENV_VAR: "not a payload"}, None, None, "not a credential payload"),
        (
            {CREDENTIAL_ENV_VAR: PAYLOAD},
            {"harness_revision": "e" * 40, "toolbox_manifest_sha256": "9" * 64},
            None,
            "this image carries toolbox",
        ),
        ({CREDENTIAL_ENV_VAR: PAYLOAD}, None, "0" * 64, "other check code"),
    ],
    ids=["no secret variable", "bad payload", "other toolbox", "other code"],
)
def test_a_run_refuses_before_any_request(
    tmp_path: Path,
    environ: dict[str, str],
    metadata: dict[str, str] | None,
    source: str | None,
    reason: str,
) -> None:
    argv = run_args(tmp_path, metadata=metadata)
    if source is not None:
        argv[argv.index("--expect-source-sha256") + 1] = source
    fake = FakeS3()
    code = live_access_check.run(
        live_access_check.parse_args(argv), environ=environ, transport=fake
    )
    record = read_record(tmp_path)
    assert code == 1 and record["outcome"] == "refused"
    assert any(reason in text for text in record["reasons"])
    assert fake.sent == [] and "requests" not in record
    assert "not a payload" not in json.dumps(record)


class _StubHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen: ClassVar[list[tuple[str, str, tuple[str, int], dict[str, str]]]] = []

    def _answer(self, status: int, headers: dict[str, str], body: bytes) -> None:
        self.send_response(status)
        for name, value in {**headers, "Content-Length": str(len(body))}.items():
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self) -> None:
        self.seen.append(
            ("GET", self.path, self.client_address, {k.lower(): v for k, v in self.headers.items()})
        )
        self._answer(200, {}, listing_body(OBJECTS, truncated=True))

    def do_HEAD(self) -> None:
        self.seen.append(
            (
                "HEAD",
                self.path,
                self.client_address,
                {k.lower(): v for k, v in self.headers.items()},
            )
        )
        key = unquote(urlsplit(self.path).path.removeprefix("/example-bucket/"))
        found = [row for row in OBJECTS if row[0] == key]
        if not found:
            self._answer(404, {}, b"")
            return
        self.send_response(200)
        self.send_header("Content-Length", str(found[0][1]))
        self.send_header("ETag", found[0][2])
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def stub_endpoint() -> Iterator[str]:
    _StubHandler.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def test_a_run_over_http_uses_one_connection_and_passes(tmp_path: Path, stub_endpoint: str) -> None:
    args = live_access_check.parse_args(run_args(tmp_path, endpoint=stub_endpoint))
    assert live_access_check.run(args, environ={CREDENTIAL_ENV_VAR: PAYLOAD}) == 0
    record = read_record(tmp_path)
    assert record["outcome"] == "pass" and record["request_count"] == MAX_REQUESTS
    seen = _StubHandler.seen
    assert [method for method, *_ in seen] == ["GET", "GET", "HEAD", "HEAD", "HEAD", "HEAD"]
    assert len({address for _m, _p, address, _h in seen}) == 1
    assert all(headers["user-agent"] == USER_AGENT for *_rest, headers in seen)
    assert ["authorization" in headers for *_rest, headers in seen] == [
        False,
        True,
        True,
        True,
        False,
        False,
    ]


def test_a_transport_only_talks_https_or_to_loopback() -> None:
    with pytest.raises(AccessCheckError):
        live_access_check.HTTPTransport("http://example.test")


# ---------------------------------------------------------------------------
# Rendering and submission


def submit_argv(tmp_path: Path, *extra: str, plan: Path = LIVE_PLAN) -> list[str]:
    images = tmp_path / "images.json"
    images.write_text(json.dumps(image_set_document()))
    return [
        "submit",
        *("--plan", str(plan)),
        *("--suite", SUITE),
        *("--image-set", str(images)),
        *("--project", "p"),
        *("--location", "us-east1"),
        *("--results-bucket", "results"),
        *extra,
    ]


SIGNING = ("--authenticated-worker-sa", "auth@example.test", "--secret-resource", AUTH_SECRET)


def test_the_job_carries_the_credential_only_as_a_signed_case_does(tmp_path: Path) -> None:
    args = live_access_check.parse_args(submit_argv(tmp_path, *SIGNING))
    job = live_access_check.render(args, now=NOW)
    assert job.job_name == f"{SUITE}-access-20261217-123456"
    assert job.destination == f"gs://results/{SUITE}/access-checks/{job.job_name}/"
    request = job.request
    task = request["taskGroups"][0]["taskSpec"]
    assert task["environment"] == {"secretVariables": {CREDENTIAL_ENV_VAR: AUTH_SECRET}}
    assert request["allocationPolicy"]["serviceAccount"] == {"email": "auth@example.test"}
    assert request["allocationPolicy"]["instances"][0]["policy"]["provisioningModel"] == "SPOT"
    assert task["maxRetryCount"] == 0
    (runnable,) = task["runnables"]
    assert "environment" not in runnable
    commands = runnable["container"]["commands"]
    arguments = dict(zip(commands[3::2], commands[4::2], strict=True))
    assert commands[:3] == ["-m", "benchmark.live_access_check", "run"]
    assert arguments["--bucket"] == "noaa-nws-fourcastnetgfs-pds"
    assert arguments["--region"] == "us-east-1"
    assert arguments["--prefix"] == ""
    assert arguments["--auth-role"] == "public-read"
    assert arguments["--plan"] == LIVE_PLAN.relative_to(ROOT).as_posix()
    assert arguments["--expect-source-sha256"] == live_access_check.source_sha256()
    assert runnable["container"]["imageUri"] == image_set_document()["image_uri"]
    assert request["labels"] == {"suite": SUITE, "role": "live-access-check"}


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        (("--authenticated-worker-sa", "auth@example.test"), "requires --secret-resource"),
        (
            ("--authenticated-worker-sa", "auth@example.test", "--secret-resource", "latest"),
            "requires --secret-resource",
        ),
        (("--secret-resource", AUTH_SECRET), "requires --authenticated-worker-sa"),
    ],
)
def test_a_signed_check_is_not_rendered_without_the_secret_reference(
    tmp_path: Path, extra: tuple[str, ...], reason: str
) -> None:
    with pytest.raises(AccessCheckError, match=reason):
        live_access_check.render(live_access_check.parse_args(submit_argv(tmp_path, *extra)))


def test_a_replay_plan_has_no_live_bucket_to_check(tmp_path: Path) -> None:
    args = live_access_check.parse_args(submit_argv(tmp_path, *SIGNING, plan=REPLAY_CANARY))
    with pytest.raises(AccessCheckError, match="replay fixture"):
        live_access_check.render(args)


def test_the_role_is_the_one_the_plans_signed_cases_resolve_to() -> None:
    from types import SimpleNamespace

    def plan(*roles: str | None) -> Any:
        return SimpleNamespace(cases=[SimpleNamespace(auth_role=role) for role in roles])

    assert live_access_check.signing_role(plan(None, "public-read", "public-read")) == (
        "public-read"
    )
    with pytest.raises(AccessCheckError, match="needs no access check"):
        live_access_check.signing_role(plan(None))
    with pytest.raises(AccessCheckError, match="several roles"):
        live_access_check.signing_role(plan("a", "b"))


def test_a_dry_run_creates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a dry run called the provider")

    monkeypatch.setattr(batch_client, "ensure_job", refuse)
    argv = submit_argv(tmp_path, *SIGNING, "--dry-run")
    assert live_access_check.main(argv) == 0
    out = capsys.readouterr().out
    assert "dry run: nothing created" in out and CREDENTIAL_ENV_VAR in out


def test_a_submission_creates_the_rendered_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[tuple[str, str, str, dict[str, Any]]] = []

    def ensure(project: str, location: str, name: str, request: dict[str, Any]) -> tuple[str, None]:
        created.append((project, location, name, request))
        return "SUBMITTED", None

    monkeypatch.setattr(batch_client, "ensure_job", ensure)
    assert live_access_check.main(submit_argv(tmp_path, *SIGNING)) == 0
    ((project, location, name, request),) = created
    assert (project, location) == ("p", "us-east1") and name.startswith(f"{SUITE}-access-")
    assert request["taskGroups"][0]["taskSpec"]["environment"]["secretVariables"] == {
        CREDENTIAL_ENV_VAR: AUTH_SECRET
    }
