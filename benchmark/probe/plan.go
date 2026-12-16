package main

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"strconv"
	"strings"
)

// The plan is JSON lines: one header line, then one request per line. The
// header's body_sha256 is the SHA-256 of every byte after the header's
// newline, so the request set is checked byte for byte, with no
// canonicalisation for two languages to agree on.
const planSchema = "s3-listing-study/replay-probe-plan/1"

// The three request shapes, in the order the study reports them.
var shapeNames = []string{"worker_page", "pivot_probe", "structure_probe"}

type planHeader struct {
	Schema        string         `json:"schema"`
	FixtureSHA256 string         `json:"fixture_sha256"`
	FixtureLayout string         `json:"fixture_layout"`
	Objects       int64          `json:"objects"`
	Seed          int64          `json:"seed"`
	Counts        map[string]int `json:"counts"`
	Generator     string         `json:"generator"`
	BodySHA256    string         `json:"body_sha256"`
}

// expectation is what the fixture says one request's answer must contain:
// entries in S3's merged order (objects and common prefixes together),
// their first and last, and whether the page is truncated.
type expectation struct {
	Count     int    `json:"count"`
	Objects   int    `json:"objects"`
	Prefixes  int    `json:"prefixes"`
	First     string `json:"first"`
	Last      string `json:"last"`
	Truncated bool   `json:"truncated"`
}

type planRequest struct {
	ID         string      `json:"id"`
	Shape      string      `json:"shape"`
	Prefix     string      `json:"prefix"`
	Delimiter  string      `json:"delimiter"`
	StartAfter string      `json:"start_after"`
	MaxKeys    int         `json:"max_keys"`
	Expect     expectation `json:"expect"`
}

type plan struct {
	Header     planHeader
	FileSHA256 string
	Requests   map[string][]planRequest
}

// classify is the shape a request's syntax puts it in. The rule is the
// replay server's documented one, restated here rather than imported: a
// delimiter makes a structure probe, otherwise max-keys of at most one makes
// a pivot probe, and anything else is a worker page.
func classify(delimiter string, maxKeys int) string {
	if delimiter != "" {
		return "structure_probe"
	}
	if maxKeys <= 1 {
		return "pivot_probe"
	}
	return "worker_page"
}

func sha256Hex(b []byte) string {
	sum := sha256.Sum256(b)
	return hex.EncodeToString(sum[:])
}

// parsePlan refuses a plan whose body does not match its header's digest, a
// request whose declared shape is not the one its syntax gives, a duplicate
// id, or an expectation that cannot be true of any listing.
func parsePlan(raw []byte) (*plan, error) {
	newline := bytes.IndexByte(raw, '\n')
	if newline < 0 {
		return nil, errors.New("plan has no request lines")
	}
	var header planHeader
	if err := strictJSON(raw[:newline], &header); err != nil {
		return nil, fmt.Errorf("plan header: %w", err)
	}
	if header.Schema != planSchema {
		return nil, fmt.Errorf("plan schema is %q, not %q", header.Schema, planSchema)
	}
	body := raw[newline+1:]
	if got := sha256Hex(body); got != header.BodySHA256 {
		return nil, fmt.Errorf("plan body digests %s, its header says %s", got, header.BodySHA256)
	}
	p := &plan{Header: header, FileSHA256: sha256Hex(raw), Requests: map[string][]planRequest{}}
	seen := map[string]bool{}
	scanner := bufio.NewScanner(bytes.NewReader(body))
	scanner.Buffer(make([]byte, 0, 64*1024), 16*1024*1024)
	line := 1
	for scanner.Scan() {
		line++
		var r planRequest
		if err := strictJSON(scanner.Bytes(), &r); err != nil {
			return nil, fmt.Errorf("plan line %d: %w", line, err)
		}
		if err := r.validate(); err != nil {
			return nil, fmt.Errorf("plan line %d (%s): %w", line, r.ID, err)
		}
		if seen[r.ID] {
			return nil, fmt.Errorf("plan line %d: duplicate id %q", line, r.ID)
		}
		seen[r.ID] = true
		p.Requests[r.Shape] = append(p.Requests[r.Shape], r)
	}
	if err := scanner.Err(); err != nil {
		return nil, err
	}
	for shape, count := range header.Counts {
		if len(p.Requests[shape]) != count {
			return nil, fmt.Errorf("plan header counts %d %s requests, body has %d", count, shape, len(p.Requests[shape]))
		}
	}
	return p, nil
}

func strictJSON(b []byte, v any) error {
	decoder := json.NewDecoder(bytes.NewReader(b))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(v); err != nil {
		return err
	}
	if decoder.More() {
		return errors.New("trailing data")
	}
	return nil
}

func (r *planRequest) validate() error {
	if r.ID == "" {
		return errors.New("empty id")
	}
	if r.MaxKeys < 0 || r.MaxKeys > 1000 {
		return fmt.Errorf("max_keys %d is outside [0, 1000]", r.MaxKeys)
	}
	if got := classify(r.Delimiter, r.MaxKeys); got != r.Shape {
		return fmt.Errorf("declared shape %s, but its syntax is a %s", r.Shape, got)
	}
	e := r.Expect
	if e.Count != e.Objects+e.Prefixes || e.Count > r.MaxKeys {
		return fmt.Errorf("expected count %d is inconsistent", e.Count)
	}
	if (e.Count == 0) != (e.First == "" && e.Last == "") || e.First > e.Last {
		return errors.New("expected first/last are inconsistent with the count")
	}
	return nil
}

// query is the request's raw query string. Every value is percent-encoded
// with only unreserved bytes and '/' left as they are, so a key's '+' or
// space cannot be read as anything else. The answer is asked for with
// encoding-type=url, so every key comes back in a form XML can carry.
func (r *planRequest) query() string {
	parts := []string{"list-type=2", "encoding-type=url", "max-keys=" + strconv.Itoa(r.MaxKeys)}
	if r.Prefix != "" {
		parts = append(parts, "prefix="+escape(r.Prefix))
	}
	if r.Delimiter != "" {
		parts = append(parts, "delimiter="+escape(r.Delimiter))
	}
	if r.StartAfter != "" {
		parts = append(parts, "start-after="+escape(r.StartAfter))
	}
	return strings.Join(parts, "&")
}

func escape(s string) string {
	var b strings.Builder
	for i := 0; i < len(s); i++ {
		c := s[i]
		switch {
		case 'a' <= c && c <= 'z', 'A' <= c && c <= 'Z', '0' <= c && c <= '9',
			c == '-', c == '_', c == '.', c == '~', c == '/':
			b.WriteByte(c)
		default:
			fmt.Fprintf(&b, "%%%02X", c)
		}
	}
	return b.String()
}

// listing is what one ListObjectsV2 answer held.
type listing struct {
	Count     int
	Objects   int
	Prefixes  int
	First     string
	Last      string
	Truncated bool
	// Ordered is whether the objects, and separately the common prefixes,
	// came in strictly ascending byte order, as S3 lists them.
	Ordered bool
}

// parseListing reads a ListObjectsV2 body. It is a scanner of its own rather
// than encoding/xml, which spent several milliseconds of CPU on a 1,000-key
// page, enough to make the client the bottleneck it is meant to rule out;
// main_test.go checks the two agree on real server answers. It reads only
// what it checks and refuses what it cannot place: a document that does not
// end in </ListBucketResult>, a missing KeyCount or IsTruncated, an answer
// that is not url-encoded (every request asks for it), or an entity in a key.
//
// Objects and common prefixes are one sequence in S3's byte order, so first
// and last are the smallest and largest of either kind.
func parseListing(body []byte) (listing, error) {
	trimmed := bytes.TrimSpace(body)
	if !bytes.Contains(trimmed, []byte("<ListBucketResult")) || !bytes.HasSuffix(trimmed, []byte("</ListBucketResult>")) {
		return listing{}, errors.New("not a complete ListBucketResult document")
	}
	keyCount, err := scalar(trimmed, "KeyCount")
	if err != nil {
		return listing{}, err
	}
	declared, err := strconv.Atoi(keyCount)
	if err != nil {
		return listing{}, fmt.Errorf("KeyCount %q", keyCount)
	}
	truncated, err := scalar(trimmed, "IsTruncated")
	if err != nil || (truncated != "true" && truncated != "false") {
		return listing{}, fmt.Errorf("IsTruncated %q", truncated)
	}
	if encoding, _ := scalar(trimmed, "EncodingType"); !strings.EqualFold(encoding, "url") {
		return listing{}, fmt.Errorf("EncodingType %q, not url", encoding)
	}
	out := listing{Truncated: truncated == "true", Ordered: true}
	collect := func(block, field string) (int, error) {
		n, previous := 0, ""
		open, closeBlock := "<"+block+">", "</"+block+">"
		rest := trimmed
		for {
			at := bytes.Index(rest, []byte(open))
			if at < 0 {
				return n, nil
			}
			rest = rest[at+len(open):]
			end := bytes.Index(rest, []byte(closeBlock))
			if end < 0 {
				return n, fmt.Errorf("unterminated %s", block)
			}
			raw, err := scalar(rest[:end], field)
			if err != nil {
				return n, err
			}
			if strings.ContainsRune(raw, '&') {
				return n, fmt.Errorf("entity in a url-encoded %s", field)
			}
			entry, err := url.QueryUnescape(raw)
			if err != nil {
				return n, err
			}
			if n > 0 && entry <= previous {
				out.Ordered = false
			}
			if out.First == "" || entry < out.First {
				out.First = entry
			}
			if entry > out.Last {
				out.Last = entry
			}
			previous = entry
			n++
			rest = rest[end+len(closeBlock):]
		}
	}
	if out.Objects, err = collect("Contents", "Key"); err != nil {
		return listing{}, err
	}
	if out.Prefixes, err = collect("CommonPrefixes", "Prefix"); err != nil {
		return listing{}, err
	}
	out.Count = out.Objects + out.Prefixes
	if declared != out.Count {
		return listing{}, fmt.Errorf("KeyCount %d disagrees with %d entries", declared, out.Count)
	}
	return out, nil
}

// scalar is the text of the first <name>...</name> in doc.
func scalar(doc []byte, name string) (string, error) {
	open := []byte("<" + name + ">")
	at := bytes.Index(doc, open)
	if at < 0 {
		return "", fmt.Errorf("no %s element", name)
	}
	value := doc[at+len(open):]
	end := bytes.Index(value, []byte("</"+name+">"))
	if end < 0 {
		return "", fmt.Errorf("unterminated %s", name)
	}
	return string(value[:end]), nil
}

// mismatch names every field of got that differs from want, or is empty.
func mismatch(want expectation, got listing) string {
	var diffs []string
	check := func(name string, w, g any) {
		if w != g {
			diffs = append(diffs, fmt.Sprintf("%s want %v got %v", name, w, g))
		}
	}
	check("count", want.Count, got.Count)
	check("objects", want.Objects, got.Objects)
	check("prefixes", want.Prefixes, got.Prefixes)
	check("first", strconv.Quote(want.First), strconv.Quote(got.First))
	check("last", strconv.Quote(want.Last), strconv.Quote(got.Last))
	check("truncated", want.Truncated, got.Truncated)
	check("ordered", true, got.Ordered)
	return strings.Join(diffs, "; ")
}
