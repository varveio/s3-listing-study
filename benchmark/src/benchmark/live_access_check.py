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
- ``run`` is that job's process, inside the toolbox. It sends at most
  ``MAX_REQUESTS`` requests, serially, over one connection, with no retries,
  and writes ``access-check-record.json``, published create-only, for every
  outcome: passed, failed and refused.

The six requests, in order:

1. ``unsigned_listing``: an unsigned ``ListObjectsV2`` first page of the
   prefix. Passes on 200 with at least one key.
2. ``signed_listing``: the same page signed. Passes on 200 with the same
   (key, size, ETag) rows in the same order as the unsigned page.
3. ``signed_head_existing``: a signed ``HeadObject`` on the page's first key.
   Passes on 200 with ``Content-Length`` and ``ETag`` equal to the listing's.
4. ``signed_head_absent``: a signed ``HeadObject`` on a key derived from the
   first key (``absent_key``) and shown absent from the bucket by the page
   itself. Passes on 404.
5. and 6. the same two ``HeadObject`` requests unsigned, recorded whatever
   they answer: some tools send ``HeadObject`` unsigned.

The check passes only if checks 1 to 4 pass. A pass shows that the signing
role could list and HEAD this prefix when the job ran, and that unsigned and
signed requests saw the same first page. It does not show that any tool will
succeed, that the whole listing agrees, or anything about request rates.

What the record never carries: credential material or identifiers, request
or response headers, request signatures, response bodies (an S3 error body
can echo the access key id), or the environment. A failed request is a status
code and, for a listing, S3's error code token. Before the record is written
it is searched for the credential's own values and for the worker's
credential-shaped patterns; a match withholds the record's content.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import http.client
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
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from benchmark.contract import CREDENTIAL_ENV_VAR

RECORD_SCHEMA = "s3-listing-study/live-access-check-record/1"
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
_ERROR_CODE_RE = re.compile(r"[A-Za-z][A-Za-z0-9.]{0,63}")
_BUCKET_RE = re.compile(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]")
_REGION_RE = re.compile(r"[a-z]{2}(-[a-z]+)+-\d")
_JOB_NAME_RE = re.compile(r"[a-z]([a-z0-9-]{0,61}[a-z0-9])?")
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]


class AccessCheckError(ValueError):
    """A check that cannot be rendered or run as asked."""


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
    def send(self, method: str, target: str, headers: Mapping[str, str]) -> Response: ...


class HTTPTransport:
    """One connection, reused for every request, serial, with no retries.

    Only the status, ``Content-Length``, ``ETag`` and a listing's body are read
    back; no header is kept.
    """

    def __init__(self, endpoint: str, *, timeout: float = HTTP_TIMEOUT_S) -> None:
        parsed = urllib.parse.urlsplit(endpoint)
        if parsed.scheme == "https" and parsed.hostname:
            self.connection: http.client.HTTPConnection = http.client.HTTPSConnection(
                parsed.hostname,
                parsed.port or 443,
                timeout=timeout,
                context=ssl.create_default_context(),
            )
        elif parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost"}:
            # Plain HTTP only to a local stub.
            self.connection = http.client.HTTPConnection(
                parsed.hostname, parsed.port or 80, timeout=timeout
            )
        else:
            raise AccessCheckError(f"endpoint {endpoint!r} is not https, or http to loopback")

    def send(self, method: str, target: str, headers: Mapping[str, str]) -> Response:
        self.connection.request(method, target, headers=dict(headers))
        response = self.connection.getresponse()
        body = response.read(MAX_BODY_BYTES + 1)
        if len(body) > MAX_BODY_BYTES:
            self.connection.close()
            raise AccessCheckError("response body exceeds the bound for a first page")
        return Response(
            status=response.status,
            content_length=response.getheader("Content-Length"),
            etag=response.getheader("ETag"),
            body=body,
        )

    def close(self) -> None:
        self.connection.close()


# ---------------------------------------------------------------------------
# The checks


@dataclass(frozen=True)
class Target:
    """Where requests go: virtual-hosted on AWS, path-style on a local stub."""

    bucket: str
    region: str
    endpoint: str | None = None

    @property
    def url(self) -> str:
        return self.endpoint or f"https://{self.bucket}.s3.{self.region}.amazonaws.com"

    @property
    def host(self) -> str:
        parsed = urllib.parse.urlsplit(self.url)
        assert parsed.netloc
        return parsed.netloc

    def path(self, key: str = "") -> str:
        encoded = _uri_encode(key, keep_slash=True)
        if self.endpoint is None:
            return "/" + encoded
        return f"/{self.bucket}/{encoded}" if key else f"/{self.bucket}"


Row = tuple[str, int, str]


def rows_sha256(rows: Sequence[Row]) -> str:
    """One digest over a page's (key, size, ETag) rows, in listed order."""
    text = json.dumps([list(row) for row in rows], ensure_ascii=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def parse_listing(body: bytes) -> tuple[list[Row], bool]:
    """A ``ListObjectsV2`` page's rows and ``IsTruncated``, keys URL-decoded."""
    root = ElementTree.fromstring(body)
    if root.tag != f"{S3_NAMESPACE}ListBucketResult":
        raise AccessCheckError("the listing body is not a ListBucketResult")
    url_encoded = (root.findtext(f"{S3_NAMESPACE}EncodingType") or "") == "url"
    rows: list[Row] = []
    for item in root.findall(f"{S3_NAMESPACE}Contents"):
        key = item.findtext(f"{S3_NAMESPACE}Key")
        size = item.findtext(f"{S3_NAMESPACE}Size")
        etag = item.findtext(f"{S3_NAMESPACE}ETag")
        if key is None or size is None or etag is None:
            raise AccessCheckError("a listed object lacks its key, size or ETag")
        rows.append((urllib.parse.unquote_plus(key) if url_encoded else key, int(size), etag))
    truncated = (root.findtext(f"{S3_NAMESPACE}IsTruncated") or "").strip() == "true"
    return rows, truncated


def error_code(body: bytes) -> str | None:
    """S3's ``<Code>`` token from an error body, and nothing else from it."""
    try:
        code = ElementTree.fromstring(body).findtext("Code")
    except ElementTree.ParseError:
        return None
    return code if code and _ERROR_CODE_RE.fullmatch(code) else None


def absent_key(first_key: str) -> str:
    """The key the absent-key HEAD asks for, derived from the page's first key.

    It extends the first key, so it sorts just after it, and carries a digest of
    it, so it names no object anyone is likely to have written.
    """
    digest = hashlib.sha256(first_key.encode()).hexdigest()[:16]
    return f"{first_key}{ABSENT_MARKER}{digest}"


def shown_absent(key: str, rows: Sequence[Row], truncated: bool) -> tuple[bool, str]:
    """Whether the page proves ``key`` absent from the bucket.

    A page lists every key from its first to its last in byte order, so a key
    that sorts inside that span and is not on the page is not in the bucket
    (at the time of the listing). A complete page covers everything after its
    first key.
    """
    keys = [row[0] for row in rows]
    if key in keys:
        return False, "the derived key is on the listed page"
    encoded = key.encode()
    if encoded <= keys[0].encode():
        return False, "the derived key does not sort after the page's first key"
    if not truncated:
        return True, "the page is the whole listing and does not contain it"
    if encoded < keys[-1].encode():
        return True, "it sorts between the page's first and last keys and is not on the page"
    return False, "it sorts after the last key of a truncated page"


@dataclass
class Checker:
    """Sends the check's requests, counts them, and builds the record's parts."""

    target: Target
    prefix: str
    credential: Credential
    transport: Transport
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    requests: list[dict[str, Any]] = field(default_factory=list)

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
        headers = {"user-agent": USER_AGENT}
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
        else:
            headers["host"] = self.target.host
        entry: dict[str, Any] = {
            "check": check,
            "method": method,
            "signed": signed,
            "key": key,
            "query": query or None,
            "started_at": started.isoformat(),
            "status": None,
        }
        response: Response | None = None
        try:
            response = self.transport.send(method, target, headers)
            entry["status"] = response.status
        except AccessCheckError as exc:
            entry["error"] = str(exc)
        except (OSError, http.client.HTTPException) as exc:
            # The exception's type only: its text is not needed to act on it.
            entry["error"] = type(exc).__name__
        entry["finished_at"] = self.clock().isoformat()
        self.requests.append(entry)
        return entry, response

    def listing(self, check: str, *, signed: bool) -> tuple[dict[str, Any], list[Row] | None]:
        params = [
            ("encoding-type", "url"),
            ("list-type", "2"),
            ("max-keys", str(PAGE_SIZE)),
            ("prefix", self.prefix),
        ]
        entry, response = self._send(check, "GET", None, params, signed=signed)
        if response is None:
            return entry, None
        if response.status != 200:
            entry["error_code"] = error_code(response.body)
            return entry, None
        try:
            rows, truncated = parse_listing(response.body)
        except (AccessCheckError, ElementTree.ParseError, ValueError) as exc:
            entry["error"] = f"the listing did not parse ({type(exc).__name__})"
            return entry, None
        entry.update(
            key_count=len(rows),
            is_truncated=truncated,
            rows_sha256=rows_sha256(rows),
            first_key=rows[0][0] if rows else None,
            last_key=rows[-1][0] if rows else None,
        )
        return entry, rows

    def head(self, check: str, key: str, *, signed: bool) -> tuple[dict[str, Any], Response | None]:
        entry, response = self._send(check, "HEAD", key, (), signed=signed)
        if response is not None:
            size = response.content_length
            entry["content_length"] = int(size) if size and size.isdigit() else None
            entry["etag"] = response.etag
        return entry, response


def _verdict(outcome: str, reason: str) -> dict[str, str]:
    return {"outcome": outcome, "reason": reason}


def run_checks(checker: Checker) -> dict[str, Any]:
    """Send the requests and judge each check; never raises for a failed request."""
    checks: dict[str, dict[str, str]] = {}
    unsigned_entry, unsigned_rows = checker.listing("unsigned_listing", signed=False)
    if unsigned_rows:
        checks["unsigned_listing"] = _verdict("pass", "200 with at least one key")
    else:
        checks["unsigned_listing"] = _verdict(
            "fail", _failure(unsigned_entry, "200 with no keys under the prefix")
        )
    signed_entry, signed_rows = checker.listing("signed_listing", signed=True)
    if not signed_rows:
        checks["signed_listing"] = _verdict(
            "fail", _failure(signed_entry, "200 with no keys under the prefix")
        )
    elif not unsigned_rows:
        checks["signed_listing"] = _verdict(
            "fail", "200, but there is no unsigned page to compare it with"
        )
    elif signed_rows != unsigned_rows or (
        signed_entry["is_truncated"] != unsigned_entry["is_truncated"]
    ):
        checks["signed_listing"] = _verdict(
            "fail", "200, but its (key, size, ETag) rows differ from the unsigned page's"
        )
    else:
        checks["signed_listing"] = _verdict(
            "pass", "200 with the unsigned page's (key, size, ETag) rows, in the same order"
        )
    page_rows = unsigned_rows or signed_rows
    page_entry = unsigned_entry if unsigned_rows else signed_entry
    absent: dict[str, Any] | None = None
    if not page_rows:
        for name in ("signed_head_existing", "signed_head_absent", *RECORDED_CHECKS):
            checks[name] = _verdict("not_run", "no listed key to address")
    else:
        first_key, size, etag = page_rows[0]
        entry, response = checker.head("signed_head_existing", first_key, signed=True)
        checks["signed_head_existing"] = _head_existing_verdict(entry, response, size, etag)
        derived = absent_key(first_key)
        proven, why = shown_absent(derived, page_rows, bool(page_entry["is_truncated"]))
        absent = {"key": derived, "derived_from": first_key, "shown_absent": proven, "why": why}
        if proven:
            entry, response = checker.head("signed_head_absent", derived, signed=True)
            checks["signed_head_absent"] = (
                _verdict("pass", "404")
                if response is not None and response.status == 404
                else _verdict("fail", _failure(entry, "expected 404"))
            )
        else:
            checks["signed_head_absent"] = _verdict("not_run", f"no absent key: {why}")
        entry, response = checker.head("unsigned_head_existing", first_key, signed=False)
        checks["unsigned_head_existing"] = _verdict("recorded", _status_text(entry))
        if proven:
            entry, response = checker.head("unsigned_head_absent", derived, signed=False)
            checks["unsigned_head_absent"] = _verdict("recorded", _status_text(entry))
        else:
            checks["unsigned_head_absent"] = _verdict("not_run", f"no absent key: {why}")
    passed = all(checks[name]["outcome"] == "pass" for name in REQUIRED_CHECKS)
    return {
        "outcome": "pass" if passed else "fail",
        "checks": checks,
        "absent_key": absent,
        "requests": checker.requests,
        "request_count": len(checker.requests),
    }


def _status_text(entry: Mapping[str, Any]) -> str:
    if entry.get("status") is None:
        return f"no response ({entry.get('error')})"
    return str(entry["status"])


def _failure(entry: Mapping[str, Any], otherwise: str) -> str:
    status = entry.get("status")
    if status is None:
        return f"no response ({entry.get('error')})"
    if status != 200:
        code = entry.get("error_code")
        return f"{status}" + (f" {code}" if code else "")
    if entry.get("error"):
        return f"200, but {entry['error']}"
    return otherwise


def _head_existing_verdict(
    entry: Mapping[str, Any], response: Response | None, size: int, etag: str
) -> dict[str, str]:
    if response is None or response.status != 200:
        return _verdict("fail", _failure(entry, "expected 200"))
    if entry.get("content_length") != size or response.etag != etag:
        return _verdict("fail", "200, but its size or ETag differs from the listing's")
    return _verdict("pass", "200 with the listing's size and ETag")


# ---------------------------------------------------------------------------
# Worker side


def source_sha256() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def check_image(metadata_path: Path, harness_revision: str, manifest_sha256: str) -> None:
    """Refuse to run unless this image carries the toolbox the job was rendered for."""
    try:
        metadata = json.loads(metadata_path.read_text())
    except (OSError, ValueError):
        raise AccessCheckError("the image's toolbox metadata is unreadable") from None
    found = (
        (metadata.get("harness_revision"), metadata.get("toolbox_manifest_sha256"))
        if isinstance(metadata, dict)
        else None
    )
    if found != (harness_revision, manifest_sha256):
        raise AccessCheckError(
            f"this image carries toolbox {found}, the job expects "
            f"{(harness_revision, manifest_sha256)}"
        )


def redacted(record: Mapping[str, Any], credential: Credential | None) -> dict[str, Any]:
    """The record, or a withheld stub if it carries a credential value or pattern."""
    from benchmark.measure import SECRET_PATTERNS

    text = json.dumps(record, sort_keys=True, default=str).encode()
    leaked = credential is not None and any(value.encode() in text for value in credential.values())
    leaked = leaked or any(pattern.search(text) for pattern in SECRET_PATTERNS.values())
    if not leaked:
        return dict(record)
    return {
        key: record[key]
        for key in ("schema", "record_type", "measurement", "bucket", "prefix", "job_name")
        if key in record
    } | {
        "outcome": "withheld",
        "reasons": ["the record matched a credential value or pattern; its content is withheld"],
    }


def publish(path: Path, destination: str) -> None:
    """The record, create-only: a ``gs://`` prefix, or a local directory for a test."""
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
        raise AccessCheckError(f"{final} exists; a record is written once")
    pending = target / f".{RECORD_NAME}.pending"
    pending.write_bytes(path.read_bytes())
    pending.replace(final)


def run(
    args: argparse.Namespace,
    *,
    environ: Mapping[str, str] | None = None,
    transport: Transport | None = None,
) -> int:
    """Refuse, fail or pass, and in every case write and publish the record."""
    environment = os.environ if environ is None else environ
    record: dict[str, Any] = {
        "schema": RECORD_SCHEMA,
        "record_type": "live-access-check",
        "measurement": False,
        "about": (
            "the effective-access check docs/methodology.md requires before a live "
            "plan's signed cells are dispatched; not a measurement of any listing tool"
        ),
        "outcome": "refused",
        "reasons": [],
        "started_at": datetime.now(UTC).isoformat(),
        "job_name": args.job_name,
        "plan": args.plan,
        "plan_sha256": args.plan_sha256,
        "bucket": args.bucket,
        "prefix": args.prefix,
        "region": args.region,
        "auth_role": args.auth_role,
        "credential_source": (
            f"the job's secret variable {CREDENTIAL_ENV_VAR}, as a signed case receives it"
        ),
        "toolbox_image_digest": args.toolbox_digest,
        "harness_revision": args.expect_harness_revision,
        "client": {
            "library": "Python http.client, with this module's SigV4 signer",
            "python": platform.python_version(),
            "source_sha256": source_sha256(),
            "user_agent": USER_AGENT,
            "connections": 1,
            "retries": 0,
            "max_requests": MAX_REQUESTS,
            "page_size": PAGE_SIZE,
        },
    }
    credential: Credential | None = None
    try:
        if args.expect_source_sha256 != record["client"]["source_sha256"]:
            raise AccessCheckError(
                "this image carries other check code than the job was rendered from"
            )
        check_image(
            Path(args.image_metadata),
            args.expect_harness_revision,
            args.expect_toolbox_manifest_sha256,
        )
        credential = credential_from_environment(environment)
    except AccessCheckError as exc:
        record["reasons"].append(str(exc))
    if credential is not None:
        target = Target(args.bucket, args.region, args.endpoint)
        record["endpoint_host"] = target.host
        checker: Checker | None = None
        try:
            sender = transport if transport is not None else HTTPTransport(target.url)
            checker = Checker(target, args.prefix, credential, sender)
            record.update(run_checks(checker))
        except Exception as exc:  # the record still says what happened, by type only
            record["outcome"] = "fail"
            record["reasons"].append(f"the check stopped: {type(exc).__name__}")
            if checker is not None:
                record["requests"] = checker.requests
                record["request_count"] = len(checker.requests)
        finally:
            if checker is not None and isinstance(checker.transport, HTTPTransport):
                checker.transport.close()
    record["finished_at"] = datetime.now(UTC).isoformat()
    final = redacted(record, credential)
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch) / RECORD_NAME
        path.write_text(json.dumps(final, indent=2, sort_keys=True) + "\n")
        publish(path, args.destination)
    print(f"live_access_check: {final['outcome']}; record at {args.destination}")
    return 0 if final["outcome"] == "pass" else 1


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
    plan = campaign.load_campaign_plan(Path(args.plan))
    if plan.replay is not None:
        raise AccessCheckError("the plan serves a replay fixture; the check is for a live bucket")
    role = signing_role(plan)
    if _BUCKET_RE.fullmatch(plan.bucket) is None:
        raise AccessCheckError(
            f"bucket {plan.bucket!r} cannot be addressed virtual-hosted over TLS by this check"
        )
    if _REGION_RE.fullmatch(plan.region) is None:
        raise AccessCheckError(f"region {plan.region!r} is not an AWS region name")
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
    running.add_argument("--endpoint", help=argparse.SUPPRESS)
    running.add_argument("--image-metadata", default=IMAGE_METADATA, help=argparse.SUPPRESS)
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
