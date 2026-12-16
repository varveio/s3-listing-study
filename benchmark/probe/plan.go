package main

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"hash"
	"io"
	"net/url"
	"strconv"
	"strings"
)

// The plan is JSON lines: one header line, then one request per line. The
// header's body_sha256 is the SHA-256 of every byte after the header's
// newline, so the request set is checked byte for byte, with no
// canonicalisation for two languages to agree on. The header also freezes
// the run's design: phases and their shape mix, the loads, durations, the
// start stagger, the connection policy and the minimum observations.
const planSchema = "s3-listing-study/replay-probe-plan/2"

// The three request shapes, in the order the study reports them.
var shapeNames = []string{"worker_page", "pivot_probe", "structure_probe"}

// The loads every phase runs, in order: one request at a time, half the
// target concurrency, the target.
var loadNames = []string{"serial", "half", "target"}

type phaseDesign struct {
	Name string         `json:"name"`
	Mix  map[string]int `json:"mix"`
}

type design struct {
	TargetConcurrency int                `json:"target_concurrency"`
	Phases            []phaseDesign      `json:"phases"`
	Loads             []string           `json:"loads"`
	WarmupS           float64            `json:"warmup_s"`
	DurationS         map[string]float64 `json:"duration_s"`
	StartStaggerMs    float64            `json:"start_stagger_ms"`
	MinObservations   int                `json:"min_observations"`
	ConnectionPolicy  string             `json:"connection_policy"`
}

// connectionPolicy is the only one this program implements; a plan states it
// so the policy is frozen with the rest of the design.
const connectionPolicy = "one keep-alive connection per worker, opened in each stage's warm-up and closed after the stage; never re-sent; a failed or closed connection is reopened for that worker's next request and counted"

type planHeader struct {
	Schema        string         `json:"schema"`
	FixtureSHA256 string         `json:"fixture_sha256"`
	FixtureLayout string         `json:"fixture_layout"`
	Objects       int64          `json:"objects"`
	Seed          int64          `json:"seed"`
	Counts        map[string]int `json:"counts"`
	Generator     string         `json:"generator"`
	Design        design         `json:"design"`
	BodySHA256    string         `json:"body_sha256"`
}

// expectation is what the fixture says one request's answer must contain.
// The two digests are SHA-256 over each entry's decoded bytes framed by an
// eight-byte big-endian length, in answer order: one over the objects' keys,
// one over the common prefixes. Together with the counts they pin every
// entry, its kind and its position.
type expectation struct {
	Count          int    `json:"count"`
	Objects        int    `json:"objects"`
	Prefixes       int    `json:"prefixes"`
	First          string `json:"first"`
	Last           string `json:"last"`
	Truncated      bool   `json:"truncated"`
	ObjectsSHA256  string `json:"objects_sha256"`
	PrefixesSHA256 string `json:"prefixes_sha256"`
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
// design this program cannot run, a request whose declared shape is not the
// one its syntax gives, a duplicate id, or an expectation that cannot be true
// of any listing.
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
	if err := header.Design.validate(p.Requests); err != nil {
		return nil, fmt.Errorf("plan design: %w", err)
	}
	return p, nil
}

func (d *design) validate(requests map[string][]planRequest) error {
	if d.TargetConcurrency < 2 {
		return errors.New("target_concurrency must be at least 2, so half differs from serial")
	}
	if strings.Join(d.Loads, ",") != strings.Join(loadNames, ",") {
		return fmt.Errorf("loads must be %v", loadNames)
	}
	for _, load := range d.Loads {
		if d.DurationS[load] <= 0 {
			return fmt.Errorf("duration_s.%s must be positive", load)
		}
	}
	if len(d.DurationS) != len(d.Loads) || d.WarmupS <= 0 || d.StartStaggerMs < 0 || d.MinObservations < 1 {
		return errors.New("warmup_s, start_stagger_ms, min_observations or duration_s is out of range")
	}
	if d.ConnectionPolicy != connectionPolicy {
		return fmt.Errorf("connection_policy %q is not the one this program implements", d.ConnectionPolicy)
	}
	if len(d.Phases) == 0 {
		return errors.New("no phases")
	}
	names := map[string]bool{}
	for _, ph := range d.Phases {
		if ph.Name == "" || names[ph.Name] {
			return fmt.Errorf("phase name %q is empty or repeated", ph.Name)
		}
		names[ph.Name] = true
		total := 0
		for shape, weight := range ph.Mix {
			if !isShape(shape) || weight < 0 {
				return fmt.Errorf("phase %s: bad mix entry %s=%d", ph.Name, shape, weight)
			}
			if weight > 0 && len(requests[shape]) == 0 {
				return fmt.Errorf("phase %s needs %s requests and the plan has none", ph.Name, shape)
			}
			total += weight
		}
		if total == 0 {
			return fmt.Errorf("phase %s has no weight on any shape", ph.Name)
		}
	}
	return nil
}

func isShape(s string) bool {
	for _, shape := range shapeNames {
		if s == shape {
			return true
		}
	}
	return false
}

// concurrency is the number of workers a load runs.
func (d *design) concurrency(load string) int {
	switch load {
	case "serial":
		return 1
	case "half":
		return max(1, d.TargetConcurrency/2)
	}
	return d.TargetConcurrency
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
	for _, v := range []string{r.Prefix, r.Delimiter, r.StartAfter} {
		if strings.IndexByte(v, 0) >= 0 {
			return errors.New("a NUL in a request parameter, which the server refuses")
		}
	}
	e := r.Expect
	if e.Count != e.Objects+e.Prefixes || e.Count > r.MaxKeys {
		return fmt.Errorf("expected count %d is inconsistent", e.Count)
	}
	if (e.Count == 0) != (e.First == "" && e.Last == "") || e.First > e.Last {
		return errors.New("expected first/last are inconsistent with the count")
	}
	if len(e.ObjectsSHA256) != 64 || len(e.PrefixesSHA256) != 64 {
		return errors.New("expected entry digests are missing")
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
	Count          int
	Objects        int
	Prefixes       int
	First          string
	Last           string
	Truncated      bool
	ObjectsSHA256  string
	PrefixesSHA256 string
	// Ordered is whether the objects, and separately the common prefixes,
	// came in strictly ascending byte order, as S3 lists them.
	Ordered bool
}

// entryDigest is the framing the plan generator uses: each entry's bytes,
// preceded by their length as an eight-byte big-endian integer.
type entryDigest struct{ h hash.Hash }

func newEntryDigest() entryDigest { return entryDigest{sha256.New()} }

func (d entryDigest) add(entry string) {
	var n [8]byte
	binary.BigEndian.PutUint64(n[:], uint64(len(entry)))
	d.h.Write(n[:])
	_, _ = io.WriteString(d.h, entry)
}

func (d entryDigest) hex() string { return hex.EncodeToString(d.h.Sum(nil)) }

// parseListing reads a ListObjectsV2 body in one pass over its tags. It is a
// scanner of its own rather than encoding/xml, which spent several
// milliseconds of CPU on a 1,000-key page, enough to make the client the
// bottleneck it is meant to rule out; main_test.go checks the two agree on
// real server answers.
//
// It refuses: a document that is not exactly one ListBucketResult ending the
// body; KeyCount, IsTruncated or EncodingType absent or repeated, or a
// NextContinuationToken that is not present exactly when the page is
// truncated; an answer that is not url-encoded (every request asks for it);
// a Contents or CommonPrefixes element that is nested, unterminated or does
// not hold exactly one Key or Prefix; an unterminated tag; and an entity
// inside a key. It does not establish XML well-formedness beyond that, the
// order of elements, or that a key's percent-encoding is canonical (a key
// escaped differently but decoding alike is accepted).
//
// Objects and common prefixes are one sequence in S3's byte order, so first
// and last are the smallest and largest of either kind.
func parseListing(body []byte) (listing, error) {
	doc := bytes.TrimSpace(body)
	out := listing{Ordered: true}
	opened := map[string]int{}
	text := map[string]string{}
	digests := map[string]entryDigest{"Contents": newEntryDigest(), "CommonPrefixes": newEntryDigest()}
	previous := map[string]string{}
	block, value, values := "", "", 0
	closedRoot := false
	textOf := func(i int) string {
		content := doc[i:]
		if next := bytes.IndexByte(content, '<'); next >= 0 {
			content = content[:next]
		}
		return string(content)
	}
	for i := 0; ; {
		lt := bytes.IndexByte(doc[i:], '<')
		if lt < 0 {
			break
		}
		lt += i
		if closedRoot {
			return listing{}, errors.New("content after </ListBucketResult>")
		}
		gt := bytes.IndexByte(doc[lt:], '>')
		if gt < 0 {
			return listing{}, errors.New("unterminated tag")
		}
		gt += lt
		tag := doc[lt+1 : gt]
		i = gt + 1
		if len(tag) == 0 || tag[0] == '?' {
			continue
		}
		if tag[0] == '/' {
			switch name := string(tag[1:]); name {
			case "ListBucketResult":
				closedRoot = true
			case "Contents", "CommonPrefixes":
				if block != name || values != 1 {
					return listing{}, fmt.Errorf("a %s that is unbalanced or does not hold one entry", name)
				}
				if strings.ContainsRune(value, '&') {
					return listing{}, fmt.Errorf("entity in a url-encoded %s entry", name)
				}
				entry, err := url.QueryUnescape(value)
				if err != nil {
					return listing{}, err
				}
				if p, seen := previous[name]; seen && entry <= p {
					out.Ordered = false
				}
				previous[name] = entry
				if out.First == "" || entry < out.First {
					out.First = entry
				}
				if entry > out.Last {
					out.Last = entry
				}
				digests[name].add(entry)
				if name == "Contents" {
					out.Objects++
				} else {
					out.Prefixes++
				}
				block = ""
			}
			continue
		}
		name := bytes.TrimSuffix(tag, []byte("/"))
		if space := bytes.IndexByte(name, ' '); space >= 0 {
			name = name[:space]
		}
		switch string(name) {
		case "Contents", "CommonPrefixes":
			if block != "" {
				return listing{}, fmt.Errorf("%s inside %s", name, block)
			}
			block, values = string(name), 0
		case "Key", "Prefix":
			if (block == "Contents") == (string(name) == "Key") && block != "" {
				value = textOf(i)
				values++
			}
		case "ListBucketResult", "KeyCount", "IsTruncated", "EncodingType", "NextContinuationToken":
			if block != "" {
				return listing{}, fmt.Errorf("%s inside %s", name, block)
			}
			opened[string(name)]++
			if _, seen := text[string(name)]; !seen {
				text[string(name)] = textOf(i)
			}
		}
	}
	if !closedRoot || opened["ListBucketResult"] != 1 || !bytes.HasSuffix(doc, []byte("</ListBucketResult>")) || block != "" {
		return listing{}, errors.New("not exactly one complete ListBucketResult document")
	}
	for _, name := range []string{"KeyCount", "IsTruncated", "EncodingType"} {
		if opened[name] != 1 {
			return listing{}, fmt.Errorf("%d %s elements", opened[name], name)
		}
	}
	declared, err := strconv.Atoi(text["KeyCount"])
	if err != nil {
		return listing{}, fmt.Errorf("KeyCount %q", text["KeyCount"])
	}
	truncated := text["IsTruncated"]
	if truncated != "true" && truncated != "false" {
		return listing{}, fmt.Errorf("IsTruncated %q", truncated)
	}
	if !strings.EqualFold(text["EncodingType"], "url") {
		return listing{}, fmt.Errorf("EncodingType %q, not url", text["EncodingType"])
	}
	if tokens := opened["NextContinuationToken"]; tokens > 1 || (tokens == 1) != (truncated == "true") {
		return listing{}, fmt.Errorf("%d NextContinuationToken elements on a page with IsTruncated %s", tokens, truncated)
	}
	out.Truncated = truncated == "true"
	out.Count = out.Objects + out.Prefixes
	if declared != out.Count {
		return listing{}, fmt.Errorf("KeyCount %d disagrees with %d entries", declared, out.Count)
	}
	out.ObjectsSHA256, out.PrefixesSHA256 = digests["Contents"].hex(), digests["CommonPrefixes"].hex()
	return out, nil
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
	check("objects_sha256", want.ObjectsSHA256, got.ObjectsSHA256)
	check("prefixes_sha256", want.PrefixesSHA256, got.PrefixesSHA256)
	check("ordered", true, got.Ordered)
	return strings.Join(diffs, "; ")
}
