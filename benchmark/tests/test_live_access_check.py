from __future__ import annotations

import base64
import http.client
import json
import re
import threading
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import parse_qsl, quote, quote_plus, unquote, urlsplit
from xml.sax.saxutils import escape as xml_escape

import pytest
import yaml

from benchmark import batch_client, live_access_check
from benchmark.contract import CREDENTIAL_ENV_VAR
from benchmark.live_access_check import (
    MAX_REQUESTS,
    RECORD_NAME,
    USER_AGENT,
    AccessCheckError,
    Checker,
    Credential,
    Page,
    Response,
    Target,
)
from tests.test_campaign import AUTH_SECRET, REPLAY_CANARY, SUITE, image_set_document

ROOT = Path(__file__).resolve().parents[2]
LIVE_PLAN = "benchmark/plans/campaigns/fourcast-live/noaa-nws-fourcastnetgfs-pds.yaml"
NOW = datetime(2026, 12, 17, 12, 34, 56, tzinfo=UTC)
# Made-up values: nothing here is, or is shaped like, a real credential.
ACCESS_KEY = "AKIDMADEUPFORTEST"
SECRET_KEY = "made/up+secret=key"
TOKEN = "made-up-session-token/+="
CREDENTIAL = Credential(ACCESS_KEY, SECRET_KEY, TOKEN)
PAYLOAD = (
    f"AWS_ACCESS_KEY_ID={ACCESS_KEY}\nAWS_SECRET_ACCESS_KEY={SECRET_KEY}\n"
    f"AWS_SESSION_TOKEN={TOKEN}\n"
)
# "10" in fullwidth digits: int() accepts it, a Content-Length must not.
FULLWIDTH_TEN = chr(0xFF11) + chr(0xFF10)
ETAG_A, ETAG_B, ETAG_C = ('"' + c * 32 + '"' for c in "abc")
OBJECTS = [
    ("gfs/2026/a.grib2", 10, ETAG_A),
    ("gfs/2026/b.grib2", 20, ETAG_B),
    ("gfs/2026/c d+e.grib2", 30, ETAG_C),
]


def secret_forms(value: str) -> list[str]:
    """How a reflected secret could be spelled in a record."""
    raw = value.encode()
    return [
        value,
        quote(value, safe=""),
        quote_plus(value),
        base64.b64encode(raw).decode(),
        raw.hex(),
    ]


FORBIDDEN = [form for value in CREDENTIAL.values() for form in secret_forms(value)]


# ---------------------------------------------------------------------------
# A stub S3: lists OBJECTS, answers HEAD, and can be told to misbehave per check.


def listing_body(
    rows: list[tuple[str, int, str]],
    *,
    truncated: str | None = "false",
) -> bytes:
    contents = "".join(
        f"<Contents><Key>{quote(key, safe='/')}</Key><Size>{size}</Size>"
        f"<ETag>{xml_escape(etag, {chr(34): '&quot;'})}</ETag></Contents>"
        for key, size, etag in rows
    )
    flag = "" if truncated is None else f"<IsTruncated>{truncated}</IsTruncated>"
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
        f"<Name>b</Name><EncodingType>url</EncodingType><KeyCount>{len(rows)}</KeyCount>"
        f"{flag}{contents}</ListBucketResult>"
    ).encode()


def error_body(code: str) -> bytes:
    # A real SignatureDoesNotMatch body echoes the access key id; the record
    # takes nothing but an allowlisted code from it.
    return (
        f"<Error><Code>{xml_escape(code)}</Code><AWSAccessKeyId>{ACCESS_KEY}</AWSAccessKeyId>"
        "<StringToSign>AWS4-HMAC-SHA256 ...</StringToSign></Error>"
    ).encode()


class FakeS3:
    """Answers the six requests from OBJECTS unless an override says otherwise."""

    def __init__(
        self,
        rows: list[tuple[str, int, str]] | None = None,
        *,
        truncated: str | None = "false",
        overrides: Mapping[tuple[str, bool], Response | Exception] | None = None,
    ) -> None:
        self.rows = OBJECTS if rows is None else rows
        self.truncated = truncated
        self.overrides = dict(overrides or {})
        self.sent: list[tuple[str, str, dict[str, str]]] = []
        self.connection_attempts = 0
        self.connections_opened = 0
        self.closed = False

    def send(self, method: str, target: str, headers: Mapping[str, str]) -> Response:
        self.connection_attempts = self.connections_opened = 1
        self.sent.append((method, target, dict(headers)))
        signed = "authorization" in headers
        kind = "list"
        key = ""
        if method == "HEAD":
            key = unquote(urlsplit(target).path.lstrip("/"))
            kind = "head-existing" if self.rows and key == self.rows[0][0] else "head-absent"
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

    def close(self) -> None:
        self.closed = True


@pytest.fixture(autouse=True)
def image_metadata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The toolbox metadata the worker reads, here a file of the test's own."""
    monkeypatch.setattr(live_access_check, "IMAGE_METADATA", str(tmp_path / "image-metadata.json"))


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
        credential=CREDENTIAL,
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
        credential=Credential(ACCESS_KEY, SECRET_KEY),
        now=NOW,
    )
    assert head["authorization"].endswith(
        "SignedHeaders=host;x-amz-content-sha256;x-amz-date, "
        "Signature=c49f796b4f8fb8a7a89f08fe226017982cbca071d2faa7e41fdef02991608f2f"
    )


def test_the_credential_never_shows_in_its_repr() -> None:
    shown = repr(CREDENTIAL)
    assert ACCESS_KEY not in shown and SECRET_KEY not in shown and TOKEN not in shown


# ---------------------------------------------------------------------------
# Where requests go


def test_the_only_host_is_the_buckets_own_virtual_hosted_name() -> None:
    target = Target("example-bucket", "us-east-1")
    assert target.host == "example-bucket.s3.us-east-1.amazonaws.com"
    transport = live_access_check.HTTPTransport.to_s3(target.host)
    connection = transport.connection
    assert isinstance(connection, http.client.HTTPSConnection)
    assert (connection.host, connection.port) == (target.host, 443)
    assert connection.auto_open == 0


@pytest.mark.parametrize(
    ("bucket", "region"),
    [
        ("evil.example.com", "us-east-1"),
        ("bucket/../x", "us-east-1"),
        ("Bucket", "us-east-1"),
        ("example-bucket", "us-east-1.evil.test"),
        ("example-bucket", "x"),
    ],
)
def test_a_target_outside_the_buckets_own_name_is_refused(bucket: str, region: str) -> None:
    with pytest.raises(AccessCheckError):
        Target(bucket, region)


def test_the_worker_takes_no_endpoint_from_its_command_line(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        live_access_check.parse_args([*run_args(tmp_path), "--endpoint", "https://e.test"])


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
    assert unsigned["key_count"] == 3 and unsigned["is_truncated"] is False
    assert result["requests"][2]["content_length"] == 10
    assert result["requests"][2]["etag"] == ETAG_A
    assert result["absent_key"] == {
        "shown_absent": True,
        "proof": "after_first_key_of_complete_page_and_not_listed",
    }
    # Every request names the study; an unsigned one carries no signing header.
    for (_method, _target, headers), entry in zip(fake.sent, result["requests"], strict=True):
        assert headers["user-agent"] == USER_AGENT
        assert ("authorization" in headers) is entry["signed"]
        assert ("x-amz-date" in headers) is entry["signed"]


def test_no_response_derived_text_reaches_a_request_entry() -> None:
    """Keys, queries and bodies are not recorded: only closed shapes."""
    result = check(FakeS3())
    text = json.dumps(result)
    for key, _size, _etag in OBJECTS:
        assert key not in text and quote(key, safe="/") not in text
    allowed = {
        "check",
        "method",
        "signed",
        "status",
        "error",
        "started_at",
        "finished_at",
        "page",
        "error_code",
        "key_count",
        "is_truncated",
        "rows_sha256",
        "content_length",
        "etag",
    }
    for entry in result["requests"]:
        assert set(entry) <= allowed


def test_the_listing_asks_for_one_first_page_of_the_prefix() -> None:
    fake = FakeS3(rows=[("gfs/2026 x/a", 1, ETAG_A)])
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
        "signed listing refused with an unknown code",
        {("list", True): Response(403, None, None, error_body("SomethingNew"))},
        {"signed_listing": "fail"},
        "403 other",
    ),
    (
        "signed listing differs",
        {
            ("list", True): Response(
                200, None, None, listing_body([*OBJECTS[:2], (OBJECTS[2][0], 30, ETAG_A)])
            )
        },
        {"signed_listing": "fail"},
        "rows or truncation differ",
    ),
    (
        "signed listing truncated differently",
        {("list", True): Response(200, None, None, listing_body(OBJECTS, truncated="true"))},
        {"signed_listing": "fail"},
        "rows or truncation differ",
    ),
    (
        "signed listing unreadable",
        {("list", True): Response(200, None, None, b"<not-xml")},
        {"signed_listing": "fail"},
        "the page is malformed",
    ),
    (
        "signed HEAD on the object refused",
        {("head-existing", True): Response(403, None, None, b"")},
        {"signed_head_existing": "fail"},
        "403",
    ),
    (
        "signed HEAD on the object with another size",
        {("head-existing", True): Response(200, "11", ETAG_A, b"")},
        {"signed_head_existing": "fail"},
        "size or ETag differs",
    ),
    (
        "signed HEAD on the object with a malformed size",
        {("head-existing", True): Response(200, FULLWIDTH_TEN, ETAG_A, b"")},
        {"signed_head_existing": "fail"},
        "size or ETag differs",
    ),
    (
        "signed HEAD on the object with another ETag",
        {("head-existing", True): Response(200, "10", ETAG_B, b"")},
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
        {("head-absent", True): Response(200, "1", ETAG_A, b"")},
        {"signed_head_absent": "fail"},
        "200; expected 404",
    ),
    (
        "connection dropped",
        {("head-existing", True): ConnectionResetError("peer reset")},
        {"signed_head_existing": "fail"},
        "no response (connection_lost)",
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
                ("head-existing", False): Response(403, FULLWIDTH_TEN, "garbage", b""),
                ("head-absent", False): Response(403, None, None, b""),
            }
        )
    )
    assert result["outcome"] == "pass"
    assert result["checks"]["unsigned_head_existing"] == {"outcome": "recorded", "reason": "403"}
    assert result["checks"]["unsigned_head_absent"] == {"outcome": "recorded", "reason": "403"}
    entry = result["requests"][4]
    assert entry["content_length"] == "unparseable" and entry["etag"] == "unparseable"


# ---------------------------------------------------------------------------
# Pages and the absent key


@pytest.mark.parametrize(
    "body",
    [
        listing_body(OBJECTS, truncated=None),
        listing_body(OBJECTS, truncated="maybe"),
        listing_body(OBJECTS, truncated=""),
        listing_body(list(reversed(OBJECTS))),
        listing_body([*OBJECTS, ("other/x", 1, ETAG_A)]),
        listing_body([(OBJECTS[0][0], 10, ETAG_A), (OBJECTS[0][0], 10, ETAG_A)]),
        listing_body([]).replace(b"ListBucketResult", b"ListAllMyBucketsResult"),
        # Two flags, the second contradicting the first.
        listing_body(OBJECTS[:1]).replace(
            b"<IsTruncated>false</IsTruncated>",
            b"<IsTruncated>false</IsTruncated><IsTruncated>true</IsTruncated>",
        ),
        # A flag with content nested inside it.
        listing_body(OBJECTS[:1]).replace(
            b"<IsTruncated>false</IsTruncated>",
            b"<IsTruncated>false<IsTruncated>true</IsTruncated></IsTruncated>",
        ),
        # The flag only inside a Contents, not on the result.
        listing_body(OBJECTS[:1], truncated=None).replace(
            b"</Contents>", b"<IsTruncated>false</IsTruncated></Contents>"
        ),
        # Two keys, or a nested key, or two sizes, in one Contents.
        listing_body(OBJECTS[:1]).replace(b"</Key>", b"</Key><Key>gfs/zzz</Key>"),
        listing_body(OBJECTS[:1]).replace(b"</Key>", b"<Key>gfs/zzz</Key></Key>"),
        listing_body(OBJECTS[:1]).replace(b"</Size>", b"</Size><Size>11</Size>"),
        listing_body(OBJECTS[:1]).replace(b"<ETag>", b"<ETag><x/>"),
        # Keys not URL-encoded as asked, or the encoding stated twice.
        listing_body(OBJECTS).replace(b"<EncodingType>url</EncodingType>", b""),
        listing_body(OBJECTS).replace(
            b"<EncodingType>url</EncodingType>",
            b"<EncodingType>url</EncodingType><EncodingType>url</EncodingType>",
        ),
    ],
    ids=[
        "no flag",
        "invalid flag",
        "empty flag",
        "out of order",
        "outside prefix",
        "duplicate key",
        "not a listing",
        "two flags",
        "nested flag",
        "flag not on the result",
        "two keys",
        "nested key",
        "two sizes",
        "nested etag",
        "no encoding",
        "two encodings",
    ],
)
def test_a_malformed_page_is_rejected_before_any_absence_is_derived(body: bytes) -> None:
    with pytest.raises(AccessCheckError):
        live_access_check.parse_listing(body, "gfs/")
    result = check(FakeS3(overrides={("list", False): Response(200, None, None, body)}))
    assert result["requests"][0]["page"] == "malformed"
    assert result["checks"]["unsigned_listing"] == {
        "outcome": "fail",
        "reason": "200, but the page is malformed",
    }
    assert result["outcome"] == "fail"


def test_a_one_row_page_without_a_truncation_flag_proves_nothing() -> None:
    """The reviewer's case: read as complete, it would have proven absence."""
    body = listing_body(OBJECTS[:1], truncated=None)
    fake = FakeS3(
        overrides={
            ("list", False): Response(200, None, None, body),
            ("list", True): Response(200, None, None, body),
        }
    )
    result = check(fake)
    assert result["outcome"] == "fail" and result["absent_key"] is None


def test_the_absent_key_is_derived_from_the_first_key_and_sorts_after_it() -> None:
    first = OBJECTS[0][0]
    derived = live_access_check.absent_key(first)
    assert derived == live_access_check.absent_key(first)
    assert derived.startswith(first + live_access_check.ABSENT_MARKER)
    assert derived.encode() > first.encode()
    assert derived != live_access_check.absent_key(OBJECTS[1][0])


@pytest.mark.parametrize(
    ("rows", "truncated", "proof"),
    [
        (OBJECTS, True, "inside_first_to_last_key_and_not_listed"),
        (OBJECTS[:1], False, "after_first_key_of_complete_page_and_not_listed"),
        (OBJECTS[:1], True, "after_last_key_of_truncated_page"),
    ],
)
def test_the_absent_key_is_shown_absent_only_inside_the_pages_range(
    rows: list[tuple[str, int, str]], truncated: bool, proof: str
) -> None:
    derived = live_access_check.absent_key(rows[0][0])
    proven, said = live_access_check.shown_absent(derived, Page(rows, truncated), "gfs/")
    assert said == proof and proven is proof.endswith("not_listed")


def test_a_constructed_key_on_the_page_or_outside_the_prefix_is_not_absent() -> None:
    derived = live_access_check.absent_key(OBJECTS[0][0])
    on_page = Page([OBJECTS[0], (derived, 1, ETAG_A), *OBJECTS[1:]], True)
    assert live_access_check.shown_absent(derived, on_page, "gfs/") == (False, "on_page")
    assert live_access_check.shown_absent(derived, Page(OBJECTS, True), "other/") == (
        False,
        "outside_prefix",
    )


def test_an_unproven_absent_key_is_not_asked_for_and_the_check_fails() -> None:
    fake = FakeS3(rows=OBJECTS[:1], truncated="true")
    result = check(fake)
    assert result["outcome"] == "fail"
    assert outcomes(result)["signed_head_absent"] == "not_run"
    assert outcomes(result)["unsigned_head_absent"] == "not_run"
    assert result["absent_key"]["shown_absent"] is False
    assert len(fake.sent) == 4


# ---------------------------------------------------------------------------
# Reflection: what an adversarial response can and cannot get into the record


def run_args(tmp_path: Path, *, metadata: Mapping[str, str] | None = None) -> list[str]:
    path = Path(live_access_check.IMAGE_METADATA)
    path.write_text(
        json.dumps(metadata or {"harness_revision": "d" * 40, "toolbox_manifest_sha256": "9" * 64})
    )
    return [
        "run",
        *("--job-name", "s3-listing-study-access-20261217-123456"),
        *("--plan", "benchmark/plans/campaigns/fourcast-live/x.yaml"),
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
    ]


def record_bytes(tmp_path: Path) -> bytes:
    return (tmp_path / "out" / RECORD_NAME).read_bytes()


def run_with(tmp_path: Path, fake: FakeS3, argv: list[str] | None = None) -> dict[str, Any]:
    args = live_access_check.parse_args(argv or run_args(tmp_path))
    live_access_check.run(args, environ={CREDENTIAL_ENV_VAR: PAYLOAD}, transport=fake)
    record: dict[str, Any] = json.loads(record_bytes(tmp_path))
    return record


@pytest.mark.parametrize("form", FORBIDDEN)
def test_a_reflected_secret_never_reaches_the_record(tmp_path: Path, form: str) -> None:
    """An adversarial server echoes a credential form in every field it controls:
    the HEAD ETag and length, the error code, a listed key and its ETag."""
    reflected = [(f"gfs/{quote(form, safe='')}", 1, form)]
    fake = FakeS3(
        overrides={
            ("list", False): Response(200, None, None, listing_body([*OBJECTS, *reflected])),
            ("list", True): Response(403, None, None, error_body(form)),
            ("head-existing", True): Response(200, form, form, b""),
            ("head-existing", False): Response(200, "10", f'"{form}"', b""),
            ("head-absent", True): Response(404, form, form, b""),
        }
    )
    record = run_with(tmp_path, fake)
    text = record_bytes(tmp_path).decode()
    assert record["outcome"] == "fail"
    for forbidden in FORBIDDEN:
        assert forbidden not in text
    assert record["requests"][1]["error_code"] == "other"
    assert record["requests"][2]["etag"] == "unparseable"


def test_the_scan_catches_every_form_and_the_generated_signatures() -> None:
    signature = "f" * 64
    clean = {"schema": live_access_check.RECORD_SCHEMA, "outcome": "pass"}
    secrets = [*CREDENTIAL.values(), signature]
    assert not live_access_check.leaks(json.dumps(clean).encode(), secrets)
    for value in secrets:
        raw = value.encode()
        for form in (
            value,
            quote(value, safe=""),
            re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), quote(value, safe="")),
            quote_plus(value),
            raw.hex(),
            raw.hex().upper(),
            base64.b64encode(raw).decode(),
            base64.urlsafe_b64encode(b"x" + raw).decode(),
            base64.b64encode(b"xy" + raw + b"z").decode(),
        ):
            text = json.dumps({**clean, "field": f"before {form} after"}).encode()
            assert live_access_check.leaks(text, secrets), (value, form)


def test_a_withheld_record_keeps_only_constants_and_the_validated_target() -> None:
    record = {"schema": live_access_check.RECORD_SCHEMA, "prefix": quote(SECRET_KEY, safe="")}
    secrets = list(CREDENTIAL.values())
    stub = json.loads(
        live_access_check.final_record(record, secrets, "example-bucket", "us-east-1")
    )
    assert stub["outcome"] == "withheld"
    assert set(stub) == {
        "schema",
        "record_type",
        "outcome",
        "measurement",
        "about",
        "reasons",
        "bucket",
        "region",
    }
    # If even the stub matched, only the fixed marker is written.
    marker = json.loads(
        live_access_check.final_record(
            record, [*secrets, "example-bucket"], "example-bucket", "us-east-1"
        )
    )
    assert marker == live_access_check.WITHHELD_MARKER


@pytest.mark.parametrize(
    ("flag", "value"),
    [
        ("--bucket", "evil.example.com"),
        ("--region", "us-east-1.evil.test"),
        ("--prefix", f"gfs/{SECRET_KEY}%"),
        ("--plan", "not/a/plan.txt"),
        ("--job-name", "Bad Name"),
    ],
)
def test_an_invalid_argument_is_a_refusal_that_records_no_value(
    tmp_path: Path, flag: str, value: str
) -> None:
    argv = run_args(tmp_path)
    argv[argv.index(flag) + 1] = value
    fake = FakeS3()
    record = run_with(tmp_path, fake, argv)
    assert record["outcome"] == "refused"
    assert record["reasons"] == [f"invalid_argument:{flag[2:].replace('-', '_')}"]
    assert value not in record_bytes(tmp_path).decode()
    assert fake.sent == [] and "requests" not in record


def test_a_run_writes_a_record_and_prints_nothing_credential_like(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeS3(overrides={("list", True): Response(403, None, None, error_body("AccessDenied"))})
    args = live_access_check.parse_args(run_args(tmp_path))
    code = live_access_check.run(args, environ={CREDENTIAL_ENV_VAR: PAYLOAD}, transport=fake)
    captured = capsys.readouterr()
    assert code == 1
    text = record_bytes(tmp_path).decode()
    record = json.loads(text)
    assert record["schema"] == live_access_check.RECORD_SCHEMA
    assert record["measurement"] is False and record["outcome"] == "fail"
    assert record["auth_role"] == "public-read" and record["connections_opened"] == 1
    assert record["requests"][1]["error_code"] == "AccessDenied"
    signatures = [
        h["authorization"].rpartition("=")[2] for _m, _t, h in fake.sent if "authorization" in h
    ]
    assert len(signatures) == 3
    for stream in (text, captured.out, captured.err):
        for forbidden in (*FORBIDDEN, *signatures, "authorization", "x-amz-date", "Signature="):
            assert forbidden not in stream
    assert captured.out == "live_access_check: fail\n" and captured.err == ""
    assert fake.closed


@pytest.mark.parametrize(
    ("environ", "metadata", "source", "reason"),
    [
        ({}, None, None, "no_secret_variable"),
        ({CREDENTIAL_ENV_VAR: "not a payload"}, None, None, "credential_unparseable"),
        (
            {CREDENTIAL_ENV_VAR: PAYLOAD},
            {"harness_revision": "e" * 40, "toolbox_manifest_sha256": "9" * 64},
            None,
            "other_toolbox",
        ),
        ({CREDENTIAL_ENV_VAR: PAYLOAD}, None, "0" * 64, "other_check_code"),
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
    record = json.loads(record_bytes(tmp_path))
    assert code == 1 and record["outcome"] == "refused"
    assert record["reasons"] == [reason]
    assert fake.sent == [] and "requests" not in record
    assert "not a payload" not in json.dumps(record)


# A credential whose values are made only of S3's safe key characters, so a
# prefix can carry them, or their hex or unpadded url-safe base64, unchanged.
SAFE_KEY_ID = "AKIDSAFECHARSONLY000"
SAFE_SECRET = "SafeCharsSecretValue0123456789abcdefGHIJ"
SAFE_PAYLOAD = f"AWS_ACCESS_KEY_ID={SAFE_KEY_ID}\nAWS_SECRET_ACCESS_KEY={SAFE_SECRET}\n"
SAFE_FORMS = [
    form
    for value in (SAFE_KEY_ID, SAFE_SECRET)
    for form in (
        value,
        value.encode().hex(),
        base64.urlsafe_b64encode(value.encode()).decode().rstrip("="),
    )
]
REFUSAL_RECORD_KEYS = {
    "schema",
    "record_type",
    "measurement",
    "about",
    "outcome",
    "reasons",
    "started_at",
    "finished_at",
    "credential_source",
    "client",
    "bucket",
    "region",
}
WITH_SAFE = {CREDENTIAL_ENV_VAR: SAFE_PAYLOAD}


@pytest.mark.parametrize("form", SAFE_FORMS)
@pytest.mark.parametrize(
    ("change", "environ", "reasons"),
    [
        (("--bucket", "evil.example.com"), WITH_SAFE, ["invalid_argument:bucket"]),
        (("--region", "zz-fictional-9"), WITH_SAFE, ["invalid_argument:region"]),
        (("--plan", "not/a/plan.txt"), WITH_SAFE, ["invalid_argument:plan"]),
        (("--expect-source-sha256", "0" * 64), WITH_SAFE, ["other_check_code"]),
        (None, {}, ["no_secret_variable"]),
        (None, {CREDENTIAL_ENV_VAR: f"garbage {SAFE_SECRET}"}, ["credential_unparseable"]),
    ],
    ids=["bucket", "region", "plan", "source", "no secret", "bad payload"],
)
def test_no_refusal_carries_a_caller_string_however_credential_shaped(
    tmp_path: Path,
    change: tuple[str, str] | None,
    environ: dict[str, str],
    reasons: list[str],
    form: str,
) -> None:
    """The reviewer's case: a refusal before the credential was parsed let a
    credential-shaped prefix through. A refusal records no caller string."""
    argv = run_args(tmp_path)
    argv[argv.index("--prefix") + 1] = f"gfs/{form}/"
    argv[argv.index("--job-name") + 1] = "a" + form.lower()[:40]
    if change is not None:
        argv[argv.index(change[0]) + 1] = change[1]
    fake = FakeS3()
    live_access_check.run(live_access_check.parse_args(argv), environ=environ, transport=fake)
    text = record_bytes(tmp_path).decode()
    record = json.loads(text)
    assert record["outcome"] == "refused" and record["reasons"] == reasons
    assert set(record) == REFUSAL_RECORD_KEYS
    for forbidden in SAFE_FORMS:
        assert forbidden not in text and forbidden.lower() not in text
    assert "gfs/" not in text and "fourcast-live" not in text
    assert record["bucket"] is None and record["region"] is None
    assert fake.sent == []


# ---------------------------------------------------------------------------
# One connection, over real HTTP to a loopback stub


class _StubHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    close_each: ClassVar[bool] = False
    seen: ClassVar[list[tuple[str, tuple[str, int], dict[str, str]]]] = []

    def _record(self) -> None:
        headers = {name.lower(): value for name, value in self.headers.items()}
        self.seen.append((self.command, self.client_address, headers))

    def _close_headers(self) -> None:
        if self.close_each:
            self.send_header("Connection", "close")
            self.close_connection = True

    def do_GET(self) -> None:
        self._record()
        body = listing_body(OBJECTS, truncated="true")
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self._close_headers()
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self) -> None:
        self._record()
        key = unquote(urlsplit(self.path).path.lstrip("/"))
        found = [row for row in OBJECTS if row[0] == key]
        self.send_response(200 if found else 404)
        self.send_header("Content-Length", str(found[0][1]) if found else "0")
        if found:
            self.send_header("ETag", found[0][2])
        self._close_headers()
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def stub_port() -> Iterator[int]:
    _StubHandler.seen = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield int(server.server_address[1])
    finally:
        _StubHandler.close_each = False
        server.shutdown()
        server.server_close()


def loopback(port: int) -> live_access_check.HTTPTransport:
    """The test-only way to a local server: injected, never chosen by argument."""
    return live_access_check.HTTPTransport(http.client.HTTPConnection("127.0.0.1", port, timeout=5))


def test_a_run_over_http_uses_one_connection_and_passes(tmp_path: Path, stub_port: int) -> None:
    args = live_access_check.parse_args(run_args(tmp_path))
    transport = loopback(stub_port)
    assert (
        live_access_check.run(args, environ={CREDENTIAL_ENV_VAR: PAYLOAD}, transport=transport) == 0
    )
    record = json.loads(record_bytes(tmp_path))
    assert record["outcome"] == "pass" and record["request_count"] == MAX_REQUESTS
    assert record["connections_opened"] == 1
    seen = _StubHandler.seen
    assert [method for method, *_ in seen] == ["GET", "GET", "HEAD", "HEAD", "HEAD", "HEAD"]
    assert len({address for _m, address, _h in seen}) == 1
    assert {headers["host"] for *_rest, headers in seen} == {
        "example-bucket.s3.us-east-1.amazonaws.com"
    }
    assert all(headers["user-agent"] == USER_AGENT for *_rest, headers in seen)
    assert ["authorization" in headers for *_rest, headers in seen] == [
        False,
        True,
        True,
        True,
        False,
        False,
    ]


def test_a_server_that_closes_the_connection_is_not_reconnected_to(
    tmp_path: Path, stub_port: int
) -> None:
    _StubHandler.close_each = True
    args = live_access_check.parse_args(run_args(tmp_path))
    transport = loopback(stub_port)
    assert (
        live_access_check.run(args, environ={CREDENTIAL_ENV_VAR: PAYLOAD}, transport=transport) == 1
    )
    record = json.loads(record_bytes(tmp_path))
    assert record["connections_opened"] == 1
    assert len(_StubHandler.seen) == 1
    # The unsigned page arrived; every later request found the connection closed.
    assert [r["error"] for r in record["requests"]] == [None] + ["connection_lost"] * 5
    assert record["checks"]["signed_listing"] == {
        "outcome": "fail",
        "reason": "no response (connection_lost)",
    }


# ---------------------------------------------------------------------------
# Rendering and submission


@pytest.fixture
def live_plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The FourCast live plan with one comment line added, in a stand-in repository.

    The committed plan is bound to a frozen release and refused at load; a copy
    whose bytes differ is a new plan, which is what a later live stage would
    bring. The check renders only a plan of the repository, so the copy's
    repository is the one it is read from.
    """
    repository = tmp_path / "repo"
    copy = repository / LIVE_PLAN
    copy.parent.mkdir(parents=True)
    copy.write_bytes(
        (ROOT / LIVE_PLAN).read_bytes() + b"\n# A test copy: not the bytes any release cites.\n"
    )
    monkeypatch.setattr(live_access_check, "REPOSITORY_ROOT", repository)
    return copy


def submit_argv(tmp_path: Path, *extra: str, plan: Path) -> list[str]:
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


def test_the_job_carries_the_credential_only_as_a_signed_case_does(
    tmp_path: Path, live_plan: Path
) -> None:
    args = live_access_check.parse_args(submit_argv(tmp_path, *SIGNING, plan=live_plan))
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
    assert "--endpoint" not in arguments
    assert arguments["--bucket"] == "noaa-nws-fourcastnetgfs-pds"
    assert arguments["--region"] == "us-east-1"
    assert arguments["--prefix"] == ""
    assert arguments["--auth-role"] == "public-read"
    assert arguments["--plan"] == LIVE_PLAN
    assert arguments["--expect-source-sha256"] == live_access_check.source_sha256()
    assert runnable["container"]["imageUri"] == image_set_document()["image_uri"]
    assert request["labels"] == {"suite": SUITE, "role": "live-access-check"}
    # What the controller renders, the worker accepts.
    rendered = live_access_check.parse_args(["run", *commands[3:]])
    for name, _recorded, shape in live_access_check._RUN_FIELDS:
        assert shape.fullmatch(getattr(rendered, name)), name


def test_the_job_runs_on_a_machine_the_reserve_can_price(tmp_path: Path, live_plan: Path) -> None:
    """The job carries the campaign's suite label, so the provider export the
    reserve prices includes it: its machine type must be one the rates file
    prices, or the export cannot be priced."""
    job = live_access_check.render(
        live_access_check.parse_args(submit_argv(tmp_path, *SIGNING, plan=live_plan)), now=NOW
    )
    policy = job.request["allocationPolicy"]["instances"][0]["policy"]
    rates = yaml.safe_load((ROOT / "benchmark/plans/spot-rates.yaml").read_text())
    assert policy["machineType"] in rates["per_hour"]
    assert job.request["taskGroups"][0]["taskSpec"]["maxRunDuration"] == "900s"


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
    tmp_path: Path, live_plan: Path, extra: tuple[str, ...], reason: str
) -> None:
    with pytest.raises(AccessCheckError, match=reason):
        live_access_check.render(
            live_access_check.parse_args(submit_argv(tmp_path, *extra, plan=live_plan))
        )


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
    tmp_path: Path,
    live_plan: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("a dry run called the provider")

    monkeypatch.setattr(batch_client, "ensure_job", refuse)
    argv = submit_argv(tmp_path, *SIGNING, "--dry-run", plan=live_plan)
    assert live_access_check.main(argv) == 0
    out = capsys.readouterr().out
    assert "dry run: nothing created" in out and CREDENTIAL_ENV_VAR in out


def test_a_submission_creates_the_rendered_job(
    tmp_path: Path, live_plan: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[tuple[str, str, str, dict[str, Any]]] = []

    def ensure(project: str, location: str, name: str, request: dict[str, Any]) -> tuple[str, None]:
        created.append((project, location, name, request))
        return "SUBMITTED", None

    monkeypatch.setattr(batch_client, "ensure_job", ensure)
    assert live_access_check.main(submit_argv(tmp_path, *SIGNING, plan=live_plan)) == 0
    ((project, location, name, request),) = created
    assert (project, location) == ("p", "us-east1") and name.startswith(f"{SUITE}-access-")
    assert request["taskGroups"][0]["taskSpec"]["environment"]["secretVariables"] == {
        CREDENTIAL_ENV_VAR: AUTH_SECRET
    }


def test_an_error_code_is_one_leaf_or_other() -> None:
    assert live_access_check.error_code(b"<Error><Code>AccessDenied</Code></Error>") == (
        "AccessDenied"
    )
    assert (
        live_access_check.error_code(b"<Error><Code>AccessDenied</Code><Code>X</Code></Error>")
        == "other"
    )
    assert live_access_check.error_code(b"<Error><Code>Access<b/>Denied</Code></Error>") == "other"
    assert live_access_check.error_code(b"<Error><Message>m</Message></Error>") is None


@pytest.mark.parametrize(
    ("region", "valid"),
    [
        ("us-east-1", True),
        ("ap-southeast-4", True),
        ("us-gov-west-1", True),
        ("eusc-de-east-1", True),
        ("me-central-1", True),
        ("zz-fictional-9", False),
        ("us-east-01", False),
        ("us-east-1.evil", False),
        ("us-" + "a" * 70 + "-east-1", False),
    ],
)
def test_a_region_is_checked_by_the_shape_of_aws_region_names(region: str, valid: bool) -> None:
    reason = live_access_check.valid_target("example-bucket", region, "")
    assert (reason is None) is valid


def test_a_refused_connection_counts_an_attempt_and_no_connection(tmp_path: Path) -> None:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    # Nothing listens on the port now: the one attempt is refused.
    args = live_access_check.parse_args(run_args(tmp_path))
    transport = loopback(port)
    code = live_access_check.run(args, environ={CREDENTIAL_ENV_VAR: PAYLOAD}, transport=transport)
    record = json.loads(record_bytes(tmp_path))
    assert code == 1
    assert record["connection_attempts"] == 1 and record["connections_opened"] == 0
    assert [r["error"] for r in record["requests"]] == ["connection_lost", "connection_lost"]


# ---------------------------------------------------------------------------
# Third review: refusals without values, hex in any case, strict key decoding


def raw_listing(encoded_keys: list[str], *, truncated: str = "false") -> bytes:
    """A page whose keys are written exactly as given, already URL-encoded."""
    contents = "".join(
        f"<Contents><Key>{key}</Key><Size>1</Size><ETag>{xml_escape(ETAG_A, {chr(34): '&quot;'})}"
        "</ETag></Contents>"
        for key in encoded_keys
    )
    return (
        '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
        f"<EncodingType>url</EncodingType><IsTruncated>{truncated}</IsTruncated>{contents}"
        "</ListBucketResult>"
    ).encode()


@pytest.mark.parametrize(
    "environ",
    [{}, {CREDENTIAL_ENV_VAR: f"garbage {SAFE_KEY_ID}"}],
    ids=["no secret", "bad payload"],
)
def test_a_refusal_without_the_credentials_values_records_no_target(
    tmp_path: Path, environ: dict[str, str]
) -> None:
    """The reviewer's case: a valid bucket name carrying the hex of the key id."""
    hex_id = SAFE_KEY_ID.encode().hex()
    argv = run_args(tmp_path)
    argv[argv.index("--bucket") + 1] = hex_id
    live_access_check.run(live_access_check.parse_args(argv), environ=environ, transport=FakeS3())
    text = record_bytes(tmp_path).decode()
    record = json.loads(text)
    assert record["outcome"] == "refused"
    assert record["bucket"] is None and record["region"] is None
    assert hex_id not in text.lower()


def mixed_case(text: str) -> str:
    return "".join(c.upper() if i % 2 else c for i, c in enumerate(text))


def test_hex_in_any_case_and_escapes_in_either_case_are_caught() -> None:
    secrets = [SAFE_SECRET, SECRET_KEY]
    hexed = mixed_case(SAFE_SECRET.encode().hex())
    # Only the escapes' hex digits change case; the value's own letters do not.
    escaped = re.sub(
        r"%[0-9A-F]{2}", lambda m: mixed_case(m.group(0).lower()), quote(SECRET_KEY, safe="")
    )
    for form in (hexed, escaped, quote(SECRET_KEY, safe="").lower()):
        assert live_access_check.leaks(json.dumps({"p": f"x{form}y"}).encode(), secrets), form


def test_a_prefix_carrying_mixed_case_hex_of_the_secret_is_withheld(tmp_path: Path) -> None:
    """The reviewer's case, on a run that is not refused: the prefix is recorded,
    so the scan must catch the secret in it in any case of hex."""
    prefix = mixed_case(SAFE_SECRET.encode().hex()) + "/"
    argv = run_args(tmp_path)
    argv[argv.index("--prefix") + 1] = prefix
    rows = [(prefix + "a", 1, ETAG_A)]
    live_access_check.run(
        live_access_check.parse_args(argv),
        environ={CREDENTIAL_ENV_VAR: SAFE_PAYLOAD},
        transport=FakeS3(rows=rows),
    )
    text = record_bytes(tmp_path).decode()
    assert json.loads(text)["outcome"] == "withheld"
    assert SAFE_SECRET.encode().hex() not in text.lower()


@pytest.mark.parametrize(
    ("encoded", "decoded"),
    [
        ("gfs/a+b%2Fc", "gfs/a b/c"),
        ("gfs/%C3%A9", "gfs/\u00e9"),
        ("gfs/%c3%a9", "gfs/\u00e9"),
    ],
)
def test_a_key_decodes_strictly(encoded: str, decoded: str) -> None:
    assert live_access_check.decode_key(encoded) == decoded


@pytest.mark.parametrize("encoded", ["gfs/%FF", "gfs/%FE", "gfs/%C3", "gfs/%G1", "gfs/%F", "gfs/%"])
def test_a_malformed_escape_or_invalid_utf8_is_refused(encoded: str) -> None:
    with pytest.raises(AccessCheckError):
        live_access_check.decode_key(encoded)


def test_distinct_invalid_keys_never_collapse_into_a_pass() -> None:
    """The reviewer's case: unsigned %FF and signed %FE once both decoded to
    U+FFFD and passed. Both pages are now malformed and no HEAD is sent."""
    fake = FakeS3(
        overrides={
            ("list", False): Response(200, None, None, raw_listing(["gfs/%FF"])),
            ("list", True): Response(200, None, None, raw_listing(["gfs/%FE"])),
        }
    )
    result = check(fake)
    assert result["outcome"] == "fail"
    assert [r["page"] for r in result["requests"]] == ["malformed", "malformed"]
    assert [method for method, *_ in fake.sent] == ["GET", "GET"]


def test_the_row_digest_separates_distinct_rows() -> None:
    a = live_access_check.rows_sha256([("gfs/a", 1, ETAG_A)])
    assert a != live_access_check.rows_sha256([("gfs/b", 1, ETAG_A)])
    assert a != live_access_check.rows_sha256([("gfs/a", 2, ETAG_A)])
    assert a != live_access_check.rows_sha256([("gfs/a", 1, ETAG_B)])
    assert live_access_check.rows_sha256([("ab", 1, "c")]) != live_access_check.rows_sha256(
        [("a", 1, "bc")]
    )


# Every refusal cause the worker can reach, as (argument changes, environment,
# toolbox metadata, the reason it records).
CALLER_BUCKET = "callerwritten-bucket-0656c31"
REFUSAL_CAUSES: list[tuple[list[tuple[str, str]], dict[str, str], dict[str, str] | None, str]] = [
    ([("--job-name", "Bad Name")], WITH_SAFE, None, "invalid_argument:job_name"),
    ([("--plan", "not/a/plan.txt")], WITH_SAFE, None, "invalid_argument:plan"),
    ([("--plan-sha256", "x")], WITH_SAFE, None, "invalid_argument:plan_sha256"),
    ([("--prefix", "gfs/%")], WITH_SAFE, None, "invalid_argument:prefix"),
    ([("--region", "zz-fictional-9")], WITH_SAFE, None, "invalid_argument:region"),
    ([("--auth-role", "Role")], WITH_SAFE, None, "invalid_argument:auth_role"),
    ([("--toolbox-digest", "latest")], WITH_SAFE, None, "invalid_argument:toolbox_digest"),
    (
        [("--expect-harness-revision", "x")],
        WITH_SAFE,
        None,
        "invalid_argument:expect_harness_revision",
    ),
    (
        [("--expect-toolbox-manifest-sha256", "x")],
        WITH_SAFE,
        None,
        "invalid_argument:expect_toolbox_manifest_sha256",
    ),
    (
        [("--expect-source-sha256", "x")],
        WITH_SAFE,
        None,
        "invalid_argument:expect_source_sha256",
    ),
    ([("--expect-source-sha256", "0" * 64)], WITH_SAFE, None, "other_check_code"),
    (
        [],
        WITH_SAFE,
        {"harness_revision": "e" * 40, "toolbox_manifest_sha256": "9" * 64},
        "other_toolbox",
    ),
    ([], WITH_SAFE, {"unexpected": "shape"}, "other_toolbox"),
    ([], {}, None, "no_secret_variable"),
    ([], {CREDENTIAL_ENV_VAR: "not a payload"}, None, "credential_unparseable"),
]


@pytest.mark.parametrize(
    ("changes", "environ", "metadata", "reason"),
    REFUSAL_CAUSES,
    ids=[cause[3] + ("" if cause[2] is None else ":metadata") for cause in REFUSAL_CAUSES],
)
def test_every_refusal_records_no_caller_written_bucket(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    changes: list[tuple[str, str]],
    environ: dict[str, str],
    metadata: dict[str, str] | None,
    reason: str,
) -> None:
    """A refusal is fixed tokens, timestamps, the schema and the job's own
    constants: a caller-written bucket, valid in shape, appears nowhere."""
    argv = run_args(tmp_path, metadata=metadata)
    argv[argv.index("--bucket") + 1] = CALLER_BUCKET
    for flag, value in changes:
        argv[argv.index(flag) + 1] = value
    fake = FakeS3()
    code = live_access_check.run(
        live_access_check.parse_args(argv), environ=environ, transport=fake
    )
    captured = capsys.readouterr()
    text = record_bytes(tmp_path).decode()
    record = json.loads(text)
    assert code == 1 and record["outcome"] == "refused" and record["reasons"] == [reason]
    assert set(record) == REFUSAL_RECORD_KEYS
    assert record["bucket"] is None and record["region"] is None
    for stream in (text, captured.out, captured.err):
        assert CALLER_BUCKET not in stream
    assert fake.sent == []


def test_an_unreadable_toolbox_metadata_is_a_refusal_with_no_target(tmp_path: Path) -> None:
    argv = run_args(tmp_path)
    argv[argv.index("--bucket") + 1] = CALLER_BUCKET
    Path(live_access_check.IMAGE_METADATA).write_text("not json")
    live_access_check.run(live_access_check.parse_args(argv), environ=WITH_SAFE, transport=FakeS3())
    text = record_bytes(tmp_path).decode()
    assert json.loads(text)["reasons"] == ["toolbox_metadata_unreadable"]
    assert CALLER_BUCKET not in text
