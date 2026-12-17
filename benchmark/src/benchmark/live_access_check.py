"""The effective-access check a live plan needs before its signed cells are dispatched.

``docs/methodology.md`` ("Live-only subjects — 2026-12-16") requires, before
the first live-only dispatch, a harness job that receives the signing
credential the way every signed case does, through the job's secret reference,
and shows that a signed listing succeeds, that a signed ``HeadObject`` answers
200 on an existing object and 404 on an absent key, and that the unsigned
reference sees the same listing. This module is that job. It is not a tool
case: nothing here enters a case identity, a ledger row or a release.

- ``submit`` reads the live plan that needs the check (its bucket, region and
  the one signing role its cases resolve to), renders one Batch job on the
  pinned toolbox, run by the authenticated worker identity with the credential
  attached as the job's secret variable exactly as a signed case's is, on Spot,
  and creates it. ``--dry-run`` prints the request and creates nothing.
- ``run`` is that job's process, inside the toolbox. It validates its own
  arguments again, addresses only ``<bucket>.s3.<region>.amazonaws.com`` over
  TLS, sends at most ``MAX_REQUESTS`` requests, serially, over one connection
  that is never reopened, with no retries and no redirects followed, and writes
  ``access-check-record.json``, create-only, for every outcome: passed, failed
  and refused.

The six requests, in order:

1. ``unsigned_listing``: an unsigned ``ListObjectsV2`` first page of the
   prefix. Passes on 200 with a well-formed page of at least one key.
2. ``signed_listing``: the same page signed. Passes on 200 with the same
   (key, size, ETag) rows in the same order and the same truncation flag.
3. ``signed_head_existing``: a signed ``HeadObject`` on the page's first key.
   Passes on 200 with ``Content-Length`` and ``ETag`` equal to the listing's.
4. ``signed_head_absent``: a signed ``HeadObject`` on a key constructed from
   the first key and shown absent by the page itself. Passes on 404.
5. and 6. the same two ``HeadObject`` requests unsigned, recorded whatever
   they answer: some tools send ``HeadObject`` unsigned.

The check passes only if checks 1 to 4 pass. A pass shows that the signing
role could list and HEAD this prefix when the job ran, and that unsigned and
signed requests saw the same first page. It does not show that any tool will
succeed, that the whole listing agrees, or anything about request rates.

**The record has closed shapes only.** Every field is a constant of this
module, a validated argument, a timestamp from this process, an integer, a
boolean, a SHA-256, or a token from a closed set. Nothing a response says is
copied as text: a listing is its status, key count, truncation flag and a
digest over its rows; a HEAD is its status, its ``Content-Length`` as an
integer and its ``ETag`` only if it has S3's ETag grammar; an S3 error code
only if it is on ``S3_ERROR_CODES``. No header, signature, body, key or
environment value is kept. As defence in depth, the serialized record is
searched for the credential's values (raw, URL-encoded, base64 and hex), for
the signatures this process generated, and for the worker's credential-shaped
patterns; on a match only a stub of constants and the validated bucket and
region is written, and if even that matches, a fixed marker.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import http.client
import itertools
import json
import os
import platform
import re
import shlex
import ssl
import sys
import tempfile
import urllib.parse
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from benchmark.contract import CREDENTIAL_ENV_VAR

RECORD_SCHEMA = "s3-listing-study/live-access-check-record/1"
RECORD_TYPE = "live-access-check"
RECORD_NAME = "access-check-record.json"
USER_AGENT = "s3-listing-study-access-check/1 (+https://github.com/varveio/s3-listing-study)"
MAX_REQUESTS = 6
PAGE_SIZE = 1000
HTTP_TIMEOUT_S = 30.0
# A listing page of 1,000 keys is a few hundred KiB; anything far larger is
# not a first page and is not read.
MAX_BODY_BYTES = 16 * 1024 * 1024
ABSENT_MARKER = "!s3-listing-study-absent-"
REQUIRED_CHECKS = (
    "unsigned_listing",
    "signed_listing",
    "signed_head_existing",
    "signed_head_absent",
)
RECORDED_CHECKS = ("unsigned_head_existing", "unsigned_head_absent")
S3_NAMESPACE = "{http://s3.amazonaws.com/doc/2006-03-01/}"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
IMAGE_METADATA = "/opt/benchmark/image-metadata.json"
TOOLBOX_PYTHON = "/usr/bin/python3"
JOB_MACHINE_TYPE = "n4-highcpu-2"
JOB_MAX_RUN_DURATION = "900s"
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
CREDENTIAL_SOURCE = f"the job's secret variable {CREDENTIAL_ENV_VAR}, as a signed case receives it"
ABOUT = (
    "the effective-access check docs/methodology.md requires before a live plan's "
    "signed cells are dispatched; not a measurement of any listing tool"
)
# The S3 error codes a record may name; any other is "other".
S3_ERROR_CODES = frozenset(
    {
        "AccessDenied",
        "AccountProblem",
        "AllAccessDisabled",
        "AuthorizationHeaderMalformed",
        "ExpiredToken",
        "InternalError",
        "InvalidAccessKeyId",
        "InvalidArgument",
        "InvalidBucketName",
        "InvalidObjectState",
        "InvalidRequest",
        "InvalidToken",
        "MethodNotAllowed",
        "NoSuchBucket",
        "NoSuchKey",
        "PermanentRedirect",
        "RequestTimeTooSkewed",
        "ServiceUnavailable",
        "SignatureDoesNotMatch",
        "SlowDown",
        "TemporaryRedirect",
        "TokenRefreshRequired",
    }
)
# What a request that got no response is recorded as.
TRANSPORT_ERRORS = (
    "connection_lost",
    "timeout",
    "tls",
    "http_protocol",
    "network",
    "body_too_large",
)
_ETAG_RE = re.compile(r'"[0-9a-f]{32}(-[0-9]{1,5})?"')
_DECIMAL_RE = re.compile(r"[0-9]{1,19}")
# Validated in both the controller and the worker.
# A bucket is one DNS label of 3 to 63 characters.
_BUCKET_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")
# An AWS region by its shape, not from a list that would go stale: an area code
# of two to four letters, an optional qualifier (gov, iso, isob, de, ...), a
# compass direction, and a number: us-east-1, us-gov-west-1, eusc-de-east-1.
# At most 23 characters, so the host's labels stay within DNS limits.
_REGION_RE = re.compile(
    r"[a-z]{2,4}(-[a-z]{2,4})?"
    r"-(north|south|east|west|central|northeast|northwest|southeast|southwest)"
    r"-[1-9][0-9]?"
)
# S3's "safe characters" for key names, and "/": a prefix outside them is refused.
_PREFIX_RE = re.compile(r"[A-Za-z0-9!_.*'()/-]{0,1024}")
_JOB_NAME_RE = re.compile(r"[a-z]([a-z0-9-]{0,61}[a-z0-9])?")
_PLAN_RE = re.compile(r"benchmark/plans/[A-Za-z0-9_-]+(/[A-Za-z0-9_.-]+)*\.yaml")
_ROLE_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
_HEX40_RE = re.compile(r"[0-9a-f]{40}")
_HEX64_RE = re.compile(r"[0-9a-f]{64}")


class AccessCheckError(ValueError):
    """A check that cannot be rendered or run as asked."""


class ConnectionLost(Exception):
    """The one connection closed, or could not be opened; it is never reopened."""


def valid_target(bucket: str, region: str, prefix: str) -> str | None:
    """Why this bucket, region and prefix cannot be checked, or ``None``."""
    if _BUCKET_RE.fullmatch(bucket) is None or ".." in bucket:
        return "the bucket is not a name this check addresses virtual-hosted over TLS"
    if _REGION_RE.fullmatch(region) is None:
        return "the region is not an AWS region name"
    if _PREFIX_RE.fullmatch(prefix) is None:
        return "the prefix is not made of S3's safe key characters"
    return None


# ---------------------------------------------------------------------------
# Signing


@dataclass(frozen=True)
class Credential:
    """The signing credential, held only in memory and never rendered."""

    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)
    session_token: str | None = field(default=None, repr=False)

    def values(self) -> tuple[str, ...]:
        return tuple(
            value
            for value in (self.access_key_id, self.secret_access_key, self.session_token)
            if value
        )


def credential_from_environment(environ: Mapping[str, str]) -> Credential:
    """The credential from the job's one secret variable, parsed as a signed case's is.

    Errors name no value: the payload's own parser reports line numbers and key
    names, and even those are not passed on.
    """
    from benchmark.measure import parse_credential_env

    blob = environ.get(CREDENTIAL_ENV_VAR)
    if not blob:
        raise AccessCheckError(
            f"a signed check requires the job's secret variable {CREDENTIAL_ENV_VAR}; "
            "render the job with --secret-resource"
        )
    try:
        parsed = parse_credential_env(blob)
    except ValueError:
        raise AccessCheckError(f"{CREDENTIAL_ENV_VAR} is not a credential payload") from None
    return Credential(
        access_key_id=parsed["AWS_ACCESS_KEY_ID"],
        secret_access_key=parsed["AWS_SECRET_ACCESS_KEY"],
        session_token=parsed.get("AWS_SESSION_TOKEN"),
    )


def _uri_encode(value: str, *, keep_slash: bool) -> str:
    return urllib.parse.quote(value, safe="/-_.~" if keep_slash else "-_.~")


def canonical_query(params: Sequence[tuple[str, str]]) -> str:
    return "&".join(
        f"{_uri_encode(key, keep_slash=False)}={_uri_encode(value, keep_slash=False)}"
        for key, value in sorted(params)
    )


def sign(
    method: str,
    host: str,
    path: str,
    params: Sequence[tuple[str, str]],
    *,
    region: str,
    credential: Credential,
    now: datetime,
) -> dict[str, str]:
    """AWS Signature Version 4 headers for a bodiless S3 request.

    ``path`` is already URI-encoded once (S3 does not encode it twice). The
    signed headers are ``host``, ``x-amz-content-sha256``, ``x-amz-date`` and,
    with a session token, ``x-amz-security-token``.
    """
    amz_date = now.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    headers = {
        "host": host,
        "x-amz-content-sha256": EMPTY_SHA256,
        "x-amz-date": amz_date,
    }
    if credential.session_token:
        headers["x-amz-security-token"] = credential.session_token
    names = sorted(headers)
    signed_headers = ";".join(names)
    canonical_request = "\n".join(
        (
            method,
            path,
            canonical_query(params),
            *(f"{name}:{headers[name].strip()}" for name in names),
            "",
            signed_headers,
            EMPTY_SHA256,
        )
    )
    scope = f"{amz_date[:8]}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        (
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical_request.encode()).hexdigest(),
        )
    )
    key = ("AWS4" + credential.secret_access_key).encode()
    for part in (amz_date[:8], region, "s3", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    headers["authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={credential.access_key_id}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return headers


# ---------------------------------------------------------------------------
# Transport


@dataclass(frozen=True)
class Response:
    status: int
    content_length: str | None
    etag: str | None
    body: bytes


class Transport(Protocol):
    connection_attempts: int
    connections_opened: int

    def send(self, method: str, target: str, headers: Mapping[str, str]) -> Response: ...

    def close(self) -> None: ...


class HTTPTransport:
    """One connection, opened once, never reopened, serial, with no retries.

    ``http.client`` reopens a closed connection on the next request unless told
    not to; here a closed connection fails every later request as
    ``ConnectionLost``. Redirects are not followed: a 3xx is a status like any
    other. Only the status, ``Content-Length``, ``ETag`` and a listing's body
    are read back.
    """

    def __init__(self, connection: http.client.HTTPConnection) -> None:
        connection.auto_open = 0
        self.connection = connection
        # At most one attempt; opened counts it only once it is established,
        # TLS handshake included on the production path.
        self.connection_attempts = 0
        self.connections_opened = 0

    @classmethod
    def to_s3(cls, host: str) -> HTTPTransport:
        """The production transport: TLS to the one host the target derives."""
        return cls(
            http.client.HTTPSConnection(
                host, 443, timeout=HTTP_TIMEOUT_S, context=ssl.create_default_context()
            )
        )

    def send(self, method: str, target: str, headers: Mapping[str, str]) -> Response:
        if self.connection_attempts == 0:
            self.connection_attempts = 1
            try:
                self.connection.connect()
            except OSError:
                self.connection.close()
                raise
            self.connections_opened = 1
        elif self.connection.sock is None:
            raise ConnectionLost
        try:
            self.connection.request(method, target, headers=dict(headers))
            response = self.connection.getresponse()
            body = response.read(MAX_BODY_BYTES + 1)
        except http.client.NotConnected:
            raise ConnectionLost from None
        if len(body) > MAX_BODY_BYTES:
            self.connection.close()
            raise AccessCheckError("body_too_large")
        return Response(
            status=response.status,
            content_length=response.getheader("Content-Length"),
            etag=response.getheader("ETag"),
            body=body,
        )

    def close(self) -> None:
        self.connection.close()


def transport_error(exc: BaseException) -> str:
    """A request that got no response, as one of ``TRANSPORT_ERRORS``."""
    if isinstance(exc, AccessCheckError) and str(exc) == "body_too_large":
        return "body_too_large"
    if isinstance(exc, ConnectionLost | http.client.RemoteDisconnected | ConnectionError):
        return "connection_lost"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ssl.SSLError):
        return "tls"
    if isinstance(exc, http.client.HTTPException):
        return "http_protocol"
    return "network"


# ---------------------------------------------------------------------------
# The checks


@dataclass(frozen=True)
class Target:
    """``<bucket>.s3.<region>.amazonaws.com``, virtual-hosted, and nothing else."""

    bucket: str
    region: str

    def __post_init__(self) -> None:
        reason = valid_target(self.bucket, self.region, "")
        if reason is not None:
            raise AccessCheckError(reason)

    @property
    def host(self) -> str:
        return f"{self.bucket}.s3.{self.region}.amazonaws.com"

    @staticmethod
    def path(key: str = "") -> str:
        return "/" + _uri_encode(key, keep_slash=True)


Row = tuple[str, int, str]


@dataclass(frozen=True)
class Page:
    rows: list[Row]
    truncated: bool


def rows_sha256(rows: Sequence[Row]) -> str:
    """One digest over a page's (key, size, ETag) rows, in listed order.

    Over the exact bytes: each key and ETag as UTF-8, length-prefixed, and each
    size as eight bytes, so distinct rows never share a digest input.
    """
    digest = hashlib.sha256(b"s3-listing-study-access-check-rows-v1\0")
    for key, size, etag in rows:
        for part in (key.encode(), etag.encode()):
            digest.update(len(part).to_bytes(8, "big") + part)
        digest.update(size.to_bytes(8, "big"))
    return digest.hexdigest()


_URL_ENCODED_RE = re.compile(r"(?:[^%]|%[0-9A-Fa-f]{2})+")


def decode_key(text: str) -> str:
    """A key as S3 URL-encodes it, decoded strictly, or ``AccessCheckError``.

    Every ``%`` begins two hex digits, ``+`` is a space (as S3 encodes one),
    and the bytes are valid UTF-8; nothing is replaced, so two distinct keys
    never decode to one.
    """
    if _URL_ENCODED_RE.fullmatch(text) is None:
        raise AccessCheckError("a malformed percent-escape in a key")
    try:
        return urllib.parse.unquote_to_bytes(text.replace("+", " ")).decode("utf-8")
    except UnicodeDecodeError:
        raise AccessCheckError("a key that is not UTF-8") from None


def _leaf(parent: ElementTree.Element, name: str) -> str:
    """The text of the one direct child ``name`` of ``parent``, which has no children."""
    found = [child for child in parent if child.tag == name]
    if len(found) != 1 or len(found[0]) != 0:
        raise AccessCheckError(f"not exactly one leaf {name}")
    return found[0].text or ""


def parse_listing(body: bytes, prefix: str) -> Page:
    """A well-formed ``ListObjectsV2`` page, or ``AccessCheckError``.

    Well-formed: exactly one ``IsTruncated``, a direct child of the result with
    no children and the text ``true`` or ``false``; exactly one
    ``EncodingType`` reading ``url``, as asked; in every ``Contents``, exactly
    one ``Key``, ``Size`` (decimal) and ``ETag``, each without children; every
    key under the prefix; and keys in strictly increasing UTF-8 byte order, as
    S3 lists them. Nothing else on the page is read.
    """
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        raise AccessCheckError("not XML") from None
    if root.tag != f"{S3_NAMESPACE}ListBucketResult":
        raise AccessCheckError("not a ListBucketResult")
    flag = _leaf(root, f"{S3_NAMESPACE}IsTruncated")
    if flag not in {"true", "false"}:
        raise AccessCheckError("no valid IsTruncated")
    if _leaf(root, f"{S3_NAMESPACE}EncodingType") != "url":
        raise AccessCheckError("keys not URL-encoded as asked")
    rows: list[Row] = []
    for item in root:
        if item.tag != f"{S3_NAMESPACE}Contents":
            continue
        key = _leaf(item, f"{S3_NAMESPACE}Key")
        size = _leaf(item, f"{S3_NAMESPACE}Size")
        etag = _leaf(item, f"{S3_NAMESPACE}ETag")
        if not key or _DECIMAL_RE.fullmatch(size) is None:
            raise AccessCheckError("an object without a key or a decimal size")
        rows.append((decode_key(key), int(size), etag))
    keys = [row[0].encode() for row in rows]
    if any(not row[0].startswith(prefix) for row in rows):
        raise AccessCheckError("a key outside the prefix")
    if any(earlier >= later for earlier, later in itertools.pairwise(keys)):
        raise AccessCheckError("keys not in increasing order")
    return Page(rows=rows, truncated=flag == "true")


def error_code(body: bytes) -> str | None:
    """S3's ``<Code>``, if it is one of ``S3_ERROR_CODES``; ``"other"`` if not."""
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return None
    if not any(child.tag == "Code" for child in root):
        return None
    try:
        code = _leaf(root, "Code")
    except AccessCheckError:
        return "other"
    return code if code in S3_ERROR_CODES else "other"


def content_length(value: str | None) -> int | str | None:
    if value is None:
        return None
    return int(value) if _DECIMAL_RE.fullmatch(value) else "unparseable"


def etag_token(value: str | None) -> str | None:
    if value is None:
        return None
    return value if _ETAG_RE.fullmatch(value) else "unparseable"


def absent_key(first_key: str) -> str:
    """The key the absent-key HEAD asks for, constructed from the page's first key.

    It extends the first key, so it sorts just after it, and carries a digest of
    it, so it names no object anyone is likely to have written.
    """
    digest = hashlib.sha256(first_key.encode()).hexdigest()[:16]
    return f"{first_key}{ABSENT_MARKER}{digest}"


def shown_absent(key: str, page: Page, prefix: str) -> tuple[bool, str]:
    """Whether a well-formed page proves ``key`` absent, and the proof as a token.

    The page's range runs from its first key to its last key if it is
    truncated, and to the end of the prefix if it is not; S3 lists every key in
    that range. A key inside the range and not among the page's keys is not in
    the bucket (at the time of the listing).
    """
    keys = [row[0] for row in page.rows]
    if not keys:
        return False, "empty_page"
    if key in keys:
        return False, "on_page"
    if not key.startswith(prefix):
        return False, "outside_prefix"
    encoded = key.encode()
    if encoded <= keys[0].encode():
        return False, "before_first_key"
    if page.truncated and encoded >= keys[-1].encode():
        return False, "after_last_key_of_truncated_page"
    if page.truncated:
        return True, "inside_first_to_last_key_and_not_listed"
    return True, "after_first_key_of_complete_page_and_not_listed"


@dataclass
class Checker:
    """Sends the check's requests, counts them, and builds the record's parts."""

    target: Target
    prefix: str
    credential: Credential
    transport: Transport
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    requests: list[dict[str, Any]] = field(default_factory=list)
    # The signatures this process generated: searched for, never recorded.
    signatures: list[str] = field(default_factory=list, repr=False)

    def _send(
        self,
        check: str,
        method: str,
        key: str | None,
        params: Sequence[tuple[str, str]],
        *,
        signed: bool,
    ) -> tuple[dict[str, Any], Response | None]:
        if len(self.requests) >= MAX_REQUESTS:
            raise AccessCheckError(f"the check sends at most {MAX_REQUESTS} requests")
        path = self.target.path(key or "")
        query = canonical_query(params)
        target = f"{path}?{query}" if query else path
        started = self.clock()
        headers = {"user-agent": USER_AGENT, "host": self.target.host}
        if signed:
            headers.update(
                sign(
                    method,
                    self.target.host,
                    path,
                    params,
                    region=self.target.region,
                    credential=self.credential,
                    now=started,
                )
            )
            self.signatures.append(headers["authorization"].rpartition("Signature=")[2])
        entry: dict[str, Any] = {
            "check": check,
            "method": method,
            "signed": signed,
            "started_at": started.isoformat(),
            "status": None,
            "error": None,
        }
        response: Response | None = None
        try:
            response = self.transport.send(method, target, headers)
            entry["status"] = response.status
        except (OSError, http.client.HTTPException, ConnectionLost, AccessCheckError) as exc:
            entry["error"] = transport_error(exc)
        entry["finished_at"] = self.clock().isoformat()
        self.requests.append(entry)
        return entry, response

    def listing(self, check: str, *, signed: bool) -> tuple[dict[str, Any], Page | None]:
        params = [
            ("encoding-type", "url"),
            ("list-type", "2"),
            ("max-keys", str(PAGE_SIZE)),
            ("prefix", self.prefix),
        ]
        entry, response = self._send(check, "GET", None, params, signed=signed)
        entry.update(page=None, error_code=None, key_count=None, is_truncated=None)
        entry["rows_sha256"] = None
        if response is None:
            return entry, None
        if response.status != 200:
            entry["error_code"] = error_code(response.body)
            return entry, None
        try:
            page = parse_listing(response.body, self.prefix)
        except AccessCheckError:
            entry["page"] = "malformed"
            return entry, None
        entry.update(
            page="well_formed",
            key_count=len(page.rows),
            is_truncated=page.truncated,
            rows_sha256=rows_sha256(page.rows),
        )
        return entry, page

    def head(self, check: str, key: str, *, signed: bool) -> tuple[dict[str, Any], Response | None]:
        entry, response = self._send(check, "HEAD", key, (), signed=signed)
        entry["content_length"] = content_length(response.content_length) if response else None
        entry["etag"] = etag_token(response.etag) if response else None
        return entry, response


def _verdict(outcome: str, reason: str) -> dict[str, str]:
    return {"outcome": outcome, "reason": reason}


def run_checks(checker: Checker) -> dict[str, Any]:
    """Send the requests and judge each check; never raises for a failed request."""
    checks: dict[str, dict[str, str]] = {}
    unsigned_entry, unsigned = checker.listing("unsigned_listing", signed=False)
    checks["unsigned_listing"] = _listing_verdict(unsigned_entry, unsigned)
    signed_entry, signed = checker.listing("signed_listing", signed=True)
    verdict = _listing_verdict(signed_entry, signed)
    if verdict["outcome"] == "pass":
        if unsigned is None or not unsigned.rows:
            verdict = _verdict("fail", "200, but there is no unsigned page to compare it with")
        elif signed != unsigned:
            verdict = _verdict(
                "fail", "200, but its rows or truncation differ from the unsigned page's"
            )
        else:
            verdict = _verdict(
                "pass", "200 with the unsigned page's (key, size, ETag) rows, in the same order"
            )
    checks["signed_listing"] = verdict
    page = unsigned if unsigned is not None and unsigned.rows else signed
    absent: dict[str, Any] | None = None
    if page is None or not page.rows:
        for name in ("signed_head_existing", "signed_head_absent", *RECORDED_CHECKS):
            checks[name] = _verdict("not_run", "no listed key to address")
    else:
        first_key, size, etag = page.rows[0]
        entry, response = checker.head("signed_head_existing", first_key, signed=True)
        checks["signed_head_existing"] = _head_existing_verdict(entry, response, size, etag)
        derived = absent_key(first_key)
        proven, proof = shown_absent(derived, page, checker.prefix)
        absent = {"shown_absent": proven, "proof": proof}
        if proven:
            entry, response = checker.head("signed_head_absent", derived, signed=True)
            checks["signed_head_absent"] = (
                _verdict("pass", "404")
                if response is not None and response.status == 404
                else _verdict("fail", _failure(entry, "expected 404"))
            )
        else:
            checks["signed_head_absent"] = _verdict("not_run", f"no absent key: {proof}")
        entry, _response = checker.head("unsigned_head_existing", first_key, signed=False)
        checks["unsigned_head_existing"] = _verdict("recorded", _status_text(entry))
        if proven:
            entry, _response = checker.head("unsigned_head_absent", derived, signed=False)
            checks["unsigned_head_absent"] = _verdict("recorded", _status_text(entry))
        else:
            checks["unsigned_head_absent"] = _verdict("not_run", f"no absent key: {proof}")
    passed = all(checks[name]["outcome"] == "pass" for name in REQUIRED_CHECKS)
    return {
        "outcome": "pass" if passed else "fail",
        "checks": checks,
        "absent_key": absent,
        "requests": checker.requests,
        "request_count": len(checker.requests),
    }


def _listing_verdict(entry: Mapping[str, Any], page: Page | None) -> dict[str, str]:
    if page is not None and page.rows:
        return _verdict("pass", "200 with a well-formed page of at least one key")
    if page is not None:
        return _verdict("fail", "200 with no keys under the prefix")
    if entry.get("page") == "malformed":
        return _verdict("fail", "200, but the page is malformed")
    return _verdict("fail", _failure(entry, "expected 200"))


def _status_text(entry: Mapping[str, Any]) -> str:
    if entry.get("status") is None:
        return f"no response ({entry.get('error')})"
    return str(entry["status"])


def _failure(entry: Mapping[str, Any], otherwise: str) -> str:
    status = entry.get("status")
    if status is None:
        return f"no response ({entry.get('error')})"
    if status != 200 and status != 404:
        code = entry.get("error_code")
        return f"{status}" + (f" {code}" if code else "")
    return f"{status}; {otherwise}"


def _head_existing_verdict(
    entry: Mapping[str, Any], response: Response | None, size: int, etag: str
) -> dict[str, str]:
    if response is None or response.status != 200:
        return _verdict("fail", _failure(entry, "expected 200"))
    if entry.get("content_length") != size or response.etag != etag:
        return _verdict("fail", "200, but its size or ETag differs from the listing's")
    return _verdict("pass", "200 with the listing's size and ETag")


# ---------------------------------------------------------------------------
# The record's defence in depth


def _base64_cores(raw: bytes) -> Iterator[bytes]:
    """The base64 characters fixed by ``raw`` alone, at each of the three
    alignments it can start at inside a longer encoded string, standard and
    URL-safe alphabets."""
    for encoder in (base64.b64encode, base64.urlsafe_b64encode):
        for offset in range(3):
            text = encoder(b"\0" * offset + raw).rstrip(b"=")
            core = text[(offset * 8 + 5) // 6 : -2]
            if len(core) >= 8:
                yield core


_ESCAPE_RE = re.compile(rb"%[0-9A-Fa-f]{2}")


def leaks(text: bytes, secrets: Sequence[str]) -> bool:
    """Whether serialized bytes carry a secret in one of the forms the scan covers.

    The forms, and no others: the value as is and JSON-escaped; percent-encoded
    (``quote`` and ``quote_plus``) with escapes in either case; hex in any
    case; base64, standard or URL-safe, at any alignment, exactly as encoded;
    and the worker's credential-shaped patterns.
    """
    from benchmark.measure import SECRET_PATTERNS

    lowered = text.lower()
    escapes_upper = _ESCAPE_RE.sub(lambda m: m.group(0).upper(), text)
    for secret in secrets:
        if not secret:
            continue
        raw = secret.encode()
        if raw in text or json.dumps(secret)[1:-1].encode() in text:
            return True
        for encoded in (urllib.parse.quote(secret, safe=""), urllib.parse.quote_plus(secret)):
            if encoded.encode() in escapes_upper:
                return True
        if raw.hex().encode() in lowered:
            return True
        if any(core in text for core in _base64_cores(raw)):
            return True
    return any(pattern.search(text) for pattern in SECRET_PATTERNS.values())


def _serialized(record: Mapping[str, Any]) -> bytes:
    return (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()


WITHHELD_MARKER = {"schema": RECORD_SCHEMA, "record_type": RECORD_TYPE, "outcome": "withheld"}


def final_record(
    record: Mapping[str, Any], secrets: Sequence[str], bucket: str | None, region: str | None
) -> bytes:
    """The record's bytes; or a stub of constants and the validated target; or a marker."""
    text = _serialized(record)
    if not leaks(text, secrets):
        return text
    stub = {
        **WITHHELD_MARKER,
        "measurement": False,
        "about": ABOUT,
        "reasons": ["the record matched a credential form or pattern; its content is withheld"],
        "bucket": bucket,
        "region": region,
    }
    text = _serialized(stub)
    return text if not leaks(text, secrets) else _serialized(WITHHELD_MARKER)


# ---------------------------------------------------------------------------
# Worker side


def source_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def check_image(metadata_path: Path, harness_revision: str, manifest_sha256: str) -> None:
    """Refuse to run unless this image carries the toolbox the job was rendered for."""
    try:
        metadata = json.loads(metadata_path.read_text())
    except (OSError, ValueError):
        raise AccessCheckError("toolbox_metadata_unreadable") from None
    found = (
        (metadata.get("harness_revision"), metadata.get("toolbox_manifest_sha256"))
        if isinstance(metadata, dict)
        else None
    )
    if found != (harness_revision, manifest_sha256):
        raise AccessCheckError("other_toolbox")


def publish(data: bytes, destination: str) -> None:
    """The record, create-only: a ``gs://`` prefix, or a local directory for a test."""
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / RECORD_NAME
        path.write_bytes(data)
        if destination.startswith("gs://"):
            from benchmark import gcs

            gcs.upload_file(path, f"{destination.rstrip('/')}/{RECORD_NAME}", create_only=True)
            return
        target = Path(destination)
        if not target.is_absolute():
            raise AccessCheckError("a local destination must be an absolute path")
        target.mkdir(parents=True, exist_ok=True)
        final = target / RECORD_NAME
        if final.exists():
            raise AccessCheckError("a record is written once")
        pending = target / f".{RECORD_NAME}.pending"
        pending.write_bytes(data)
        pending.replace(final)


# Each run argument, the field it is recorded as, and the shape it must have.
_RUN_FIELDS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ("job_name", "job_name", _JOB_NAME_RE),
    ("plan", "plan", _PLAN_RE),
    ("plan_sha256", "plan_sha256", _HEX64_RE),
    ("bucket", "bucket", _BUCKET_RE),
    ("prefix", "prefix", _PREFIX_RE),
    ("region", "region", _REGION_RE),
    ("auth_role", "auth_role", _ROLE_RE),
    ("toolbox_digest", "toolbox_image_digest", _DIGEST_RE),
    ("expect_harness_revision", "harness_revision", _HEX40_RE),
    ("expect_toolbox_manifest_sha256", "toolbox_manifest_sha256", _HEX64_RE),
    ("expect_source_sha256", "expected_source_sha256", _HEX64_RE),
)

# What a refusal may say: nothing else, and nothing the caller wrote.
REFUSALS = frozenset(
    {
        "no_secret_variable",
        "credential_unparseable",
        "target_refused",
        "other_check_code",
        "other_toolbox",
        "toolbox_metadata_unreadable",
        "refused",
        *(f"invalid_argument:{name}" for name, _recorded, _shape in _RUN_FIELDS),
    }
)


def run(
    args: argparse.Namespace,
    *,
    environ: Mapping[str, str] | None = None,
    transport: Transport | None = None,
) -> int:
    """Refuse, fail or pass, and in every case write and publish the record.

    The credential is parsed first, so the final scan always has its values. A
    refusal records no caller-supplied string: its reasons are tokens from
    ``REFUSALS`` and its target is the bucket and region only if each passed
    validation. Only a run that passed every check of its arguments, its image
    and its credential records the validated arguments.

    ``transport`` exists for tests, which reach a stub through it; it cannot be
    chosen from the command line, the environment or a plan. Without it the
    one transport is TLS to the host the validated bucket and region derive.
    """
    environment = os.environ if environ is None else environ
    record: dict[str, Any] = {
        "schema": RECORD_SCHEMA,
        "record_type": RECORD_TYPE,
        "measurement": False,
        "about": ABOUT,
        "outcome": "refused",
        "reasons": [],
        "started_at": datetime.now(UTC).isoformat(),
        "credential_source": CREDENTIAL_SOURCE,
        "client": {
            "library": "Python http.client, with this module's SigV4 signer",
            "python": platform.python_version(),
            "source_sha256": source_sha256(),
            "user_agent": USER_AGENT,
            "retries": 0,
            "redirects_followed": False,
            "max_requests": MAX_REQUESTS,
            "page_size": PAGE_SIZE,
        },
    }
    reasons: list[str] = record["reasons"]
    credential: Credential | None = None
    try:
        credential = credential_from_environment(environment)
    except AccessCheckError:  # its text is not recorded
        reasons.append(
            "no_secret_variable"
            if not environment.get(CREDENTIAL_ENV_VAR)
            else "credential_unparseable"
        )
    validated: dict[str, str] = {}
    for name, recorded, shape in _RUN_FIELDS:
        value = getattr(args, name)
        if isinstance(value, str) and shape.fullmatch(value) is not None:
            validated[recorded] = value
        else:
            reasons.append(f"invalid_argument:{name}")
    if not reasons and valid_target(args.bucket, args.region, args.prefix) is not None:
        reasons.append("target_refused")
    if not reasons and args.expect_source_sha256 != record["client"]["source_sha256"]:
        reasons.append("other_check_code")
    if not reasons:
        try:
            check_image(
                Path(IMAGE_METADATA),
                args.expect_harness_revision,
                args.expect_toolbox_manifest_sha256,
            )
        except AccessCheckError as exc:
            reasons.append(str(exc))
    # Tokens only, whatever raised them.
    reasons[:] = [reason if reason in REFUSALS else "refused" for reason in reasons]
    checker: Checker | None = None
    if reasons:
        # Only what passed its own validation, and only when the credential's
        # values are there for the final scan to look for; otherwise nothing.
        known = credential is not None
        record["bucket"] = validated.get("bucket") if known else None
        record["region"] = validated.get("region") if known else None
    else:
        assert credential is not None
        record.update(validated)
        target = Target(args.bucket, args.region)
        record["endpoint_host"] = target.host
        sender = transport if transport is not None else HTTPTransport.to_s3(target.host)
        checker = Checker(target, args.prefix, credential, sender)
        try:
            record.update(run_checks(checker))
        except Exception:  # the record still says the check stopped; no text from it
            record["outcome"] = "fail"
            reasons.append("check_stopped")
            record["requests"] = checker.requests
            record["request_count"] = len(checker.requests)
        finally:
            record["connection_attempts"] = sender.connection_attempts
            record["connections_opened"] = sender.connections_opened
            sender.close()
    record["finished_at"] = datetime.now(UTC).isoformat()
    secrets = [
        *(credential.values() if credential is not None else ()),
        *(checker.signatures if checker is not None else ()),
    ]
    data = final_record(record, secrets, record.get("bucket"), record.get("region"))
    publish(data, args.destination)
    outcome = json.loads(data)["outcome"]
    print(f"live_access_check: {outcome}")
    return 0 if outcome == "pass" else 1


# ---------------------------------------------------------------------------
# Controller side


@dataclass(frozen=True)
class Job:
    job_name: str
    destination: str
    request: dict[str, Any]


def signing_role(plan: Any) -> str:
    """The one role the plan's signed cases resolve to."""
    roles: list[str] = sorted(
        {str(case.auth_role) for case in plan.cases if case.auth_role is not None}
    )
    if not roles:
        raise AccessCheckError("no case in the plan signs; it needs no access check")
    if len(roles) > 1:
        raise AccessCheckError(f"the plan's cases sign under several roles: {', '.join(roles)}")
    if _ROLE_RE.fullmatch(roles[0]) is None:
        raise AccessCheckError(f"role {roles[0]!r} is not a role name")
    return roles[0]


def render(args: argparse.Namespace, *, now: datetime | None = None) -> Job:
    from benchmark import campaign
    from benchmark.drivers.gcp_batch import HYPERDISK_BOOT_DISK, SECRET_RE
    from benchmark.ledger import validate_suite

    suite = validate_suite(args.suite)
    try:
        plan_path = Path(args.plan).resolve().relative_to(REPOSITORY_ROOT).as_posix()
    except ValueError:
        raise AccessCheckError("the plan must be a file of this repository") from None
    if _PLAN_RE.fullmatch(plan_path) is None:
        raise AccessCheckError(f"plan {plan_path!r} is not under benchmark/plans/")
    plan = campaign.load_campaign_plan(Path(args.plan))
    if plan.replay is not None:
        raise AccessCheckError("the plan serves a replay fixture; the check is for a live bucket")
    role = signing_role(plan)
    reason = valid_target(plan.bucket, plan.region, campaign.TARGET_PREFIX)
    if reason is not None:
        raise AccessCheckError(f"{plan.bucket} in {plan.region}: {reason}")
    if not args.authenticated_worker_sa or any(c.isspace() for c in args.authenticated_worker_sa):
        raise AccessCheckError(
            f"a signed check runs as the signing worker identity: role {role} requires "
            "--authenticated-worker-sa"
        )
    if not args.secret_resource or SECRET_RE.fullmatch(args.secret_resource) is None:
        raise AccessCheckError(
            f"a signed check receives its credential through the job's secret reference: "
            f"role {role} requires --secret-resource projects/<p>/secrets/<s>/versions/<v>"
        )
    if (args.network is None) != (args.subnetwork is None):
        raise AccessCheckError("network and subnetwork must be supplied together")
    images = campaign.load_image_set(args.image_set, set())
    stamp = (now or datetime.now(UTC)).astimezone(UTC).strftime("%Y%m%d-%H%M%S")
    job_name = f"{suite}-access-{stamp}"
    if _JOB_NAME_RE.fullmatch(job_name) is None:
        raise AccessCheckError(f"job name {job_name!r} is not a Batch job id")
    destination = f"gs://{args.results_bucket}/{suite}/access-checks/{job_name}/"
    commands = [
        *("-m", "benchmark.live_access_check", "run"),
        *("--job-name", job_name),
        *("--plan", plan_path),
        *("--plan-sha256", plan.digest),
        *("--bucket", plan.bucket),
        *("--prefix", campaign.TARGET_PREFIX),
        *("--region", plan.region),
        *("--auth-role", role),
        *("--toolbox-digest", images.image_uri.rpartition("@")[2]),
        *("--expect-harness-revision", images.harness_revision),
        *("--expect-toolbox-manifest-sha256", images.toolbox_manifest_sha256),
        *("--expect-source-sha256", source_sha256()),
        *("--destination", destination),
    ]
    policy: dict[str, Any] = {
        "machineType": JOB_MACHINE_TYPE,
        "provisioningModel": args.provisioning,
        "bootDisk": {**HYPERDISK_BOOT_DISK, "sizeGb": "100"},
    }
    allocation: dict[str, Any] = {
        "instances": [{"policy": policy}],
        "serviceAccount": {"email": args.authenticated_worker_sa},
    }
    if args.zone:
        allocation["location"] = {"allowedLocations": [f"zones/{args.zone.removeprefix('zones/')}"]}
    if args.network and args.subnetwork:
        allocation["network"] = {
            "networkInterfaces": [{"network": args.network, "subnetwork": args.subnetwork}]
        }
    request = {
        "labels": {"suite": suite, "role": "live-access-check"},
        "taskGroups": [
            {
                "taskCount": "1",
                "parallelism": "1",
                "taskSpec": {
                    "runnables": [
                        {
                            "container": {
                                "imageUri": images.image_uri,
                                "commands": commands,
                                "options": shlex.join(("--entrypoint", TOOLBOX_PYTHON)),
                            }
                        }
                    ],
                    # The one variable a signed case's job carries, and nothing else.
                    "environment": {"secretVariables": {CREDENTIAL_ENV_VAR: args.secret_resource}},
                    "computeResource": {"cpuMilli": "1000", "memoryMib": "1024"},
                    "maxRetryCount": 0,
                    "maxRunDuration": JOB_MAX_RUN_DURATION,
                },
            }
        ],
        "allocationPolicy": allocation,
        "logsPolicy": {"destination": "CLOUD_LOGGING"},
    }
    return Job(job_name=job_name, destination=destination, request=request)


def submit(args: argparse.Namespace) -> int:
    job = render(args)
    print(f"job {job.job_name}")
    print(f"record {job.destination}{RECORD_NAME}")
    print(json.dumps(job.request, indent=2, sort_keys=True))
    if args.dry_run:
        print("dry run: nothing created")
        return 0
    from benchmark import batch_client

    state, detail = batch_client.ensure_job(args.project, args.location, job.job_name, job.request)
    print(f"{job.job_name}: {state}" + (f" ({detail})" if detail else ""))
    return 0 if state == "SUBMITTED" else 1


# ---------------------------------------------------------------------------
# Command line


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m benchmark.live_access_check")
    commands = parser.add_subparsers(dest="command", required=True)

    submitting = commands.add_parser("submit", help="render and create the check's Batch job")
    submitting.add_argument("--plan", required=True, help="the live plan that needs the check")
    submitting.add_argument("--suite", required=True)
    submitting.add_argument("--image-set", required=True)
    submitting.add_argument("--project", required=True)
    submitting.add_argument("--location", required=True)
    submitting.add_argument("--results-bucket", required=True)
    submitting.add_argument("--authenticated-worker-sa")
    submitting.add_argument("--secret-resource")
    # Accepted so the campaign's provider flags pass through unchanged; the check
    # runs as the signing worker only.
    submitting.add_argument("--anonymous-worker-sa", help=argparse.SUPPRESS)
    submitting.add_argument("--network")
    submitting.add_argument("--subnetwork")
    submitting.add_argument("--zone")
    submitting.add_argument("--provisioning", choices=("SPOT", "STANDARD"), default="SPOT")
    submitting.add_argument("--dry-run", action="store_true")

    running = commands.add_parser("run", help="the check's process, inside the toolbox")
    running.add_argument("--job-name", required=True)
    running.add_argument("--plan", required=True)
    running.add_argument("--plan-sha256", required=True)
    running.add_argument("--bucket", required=True)
    running.add_argument("--prefix", required=True)
    running.add_argument("--region", required=True)
    running.add_argument("--auth-role", required=True)
    running.add_argument("--toolbox-digest", required=True)
    running.add_argument("--expect-harness-revision", required=True)
    running.add_argument("--expect-toolbox-manifest-sha256", required=True)
    running.add_argument("--expect-source-sha256", required=True)
    running.add_argument("--destination", required=True)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if args.command == "run":
        return run(args)
    from benchmark.ledger import CampaignError

    try:
        return submit(args)
    except (AccessCheckError, CampaignError, OSError) as exc:
        print(f"live_access_check: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
