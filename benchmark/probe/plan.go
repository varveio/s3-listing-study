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
	TargetConcurrency int                           `json:"target_concurrency"`
	Phases            []phaseDesign                 `json:"phases"`
	Loads             []string                      `json:"loads"`
	WarmupS           float64                       `json:"warmup_s"`
	DurationS         map[string]map[string]float64 `json:"duration_s"`
	StartStaggerMs    float64                       `json:"start_stagger_ms"`
	MinObservations   int                           `json:"min_observations"`
	ConnectionPolicy  string                        `json:"connection_policy"`
	// SizedFor is what the generator sized the stages for (the served
	// deadlines and its assumptions); the probe carries it and reads none of it.
	SizedFor json.RawMessage `json:"sized_for"`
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
	if d.TargetConcurrency < 4 {
		return errors.New("target_concurrency must be at least 4, so half the target differs from both serial and the target")
	}
	if strings.Join(d.Loads, ",") != strings.Join(loadNames, ",") {
		return fmt.Errorf("loads must be %v", loadNames)
	}
	if d.WarmupS <= 0 || d.StartStaggerMs < 0 || d.MinObservations < 1 || len(d.DurationS) != len(d.Phases) {
		return errors.New("warmup_s, start_stagger_ms, min_observations or duration_s is out of range")
	}
	stagger := d.StartStaggerMs / 1000
	if stagger >= d.WarmupS {
		return errors.New("start_stagger_ms must fit inside warmup_s")
	}
	for _, ph := range d.Phases {
		lengths := d.DurationS[ph.Name]
		if len(lengths) != len(d.Loads) {
			return fmt.Errorf("duration_s.%s must give every load a length", ph.Name)
		}
		for _, load := range d.Loads {
			if lengths[load] <= stagger {
				return fmt.Errorf("duration_s.%s.%s must be longer than the start stagger", ph.Name, load)
			}
		}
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

// The frozen v0.6.0 renderer's fixed prolog and root (internal/replay/s3
// xml.go xmlDecl and listOpen). Every element it writes is <Name>text</Name>
// or <Name> children </Name>, with no whitespace, attributes, comments, CDATA
// or processing instructions anywhere after the prolog, and only these
// elements under these parents (xml.go RenderList and contents; "" is the
// root). Contents, CommonPrefixes and Owner hold elements, every other one
// text.
var elements = map[string]map[string]bool{
	"": set("Name", "Prefix", "ContinuationToken", "StartAfter", "NextContinuationToken",
		"KeyCount", "MaxKeys", "Delimiter", "EncodingType", "IsTruncated", "Contents", "CommonPrefixes"),
	"Contents": set("Key", "LastModified", "ETag", "ChecksumAlgorithm", "ChecksumType", "Size",
		"Owner", "StorageClass"),
	"CommonPrefixes": set("Prefix"),
	"Owner":          set("ID", "DisplayName"),
}

func set(names ...string) map[string]bool {
	m := map[string]bool{}
	for _, n := range names {
		m[n] = true
	}
	return m
}

const (
	xmlProlog = `<?xml version="1.0" encoding="UTF-8"?>` + "\n"
	listOpen  = `<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">`
	listClose = "</ListBucketResult>"
)

// parseListing reads a ListObjectsV2 body in one pass and refuses, as a
// protocol error, anything outside what it validates:
//
//   - the fixed prolog and root, then only <Name> and </Name> tags of
//     letters, properly nested, each element one the renderer writes under
//     its parent (elements), with text only directly inside a leaf element;
//     so no comment, CDATA, processing instruction, attribute, whitespace in
//     a tag, self-closing tag, or text beside an element;
//   - every key and common prefix in the renderer's encoding-type=url
//     grammar exactly (output.go urlPlain and AppendPercentEncoded): A-Z a-z
//     0-9 - _ . / * as themselves, '+' for a space, and %XX with upper-case
//     hex for any other byte, so the encoding is canonical and no raw byte,
//     entity or line break reaches the decoder;
//   - other leaf text as the renderer escapes it (output.go XMLEntity): the
//     five named entities, &#x..; for the other C0 controls, and no raw C0
//     control but TAB, LF and CR;
//   - exactly one KeyCount, IsTruncated and EncodingType=url under the root,
//     a NextContinuationToken exactly when the page is truncated, and
//     exactly one Key or Prefix in each Contents or CommonPrefixes.
//
// It does not interpret the values of elements it does not check (an ETag, a
// timestamp), and it is not a general XML parser. main_test.go checks it
// against encoding/xml on real answers and against mutations a conforming
// parser would read differently.
//
// Objects and common prefixes are one sequence in S3's byte order, so first
// and last are the smallest and largest of either kind.
func parseListing(body []byte) (listing, error) {
	if !bytes.HasPrefix(body, []byte(xmlProlog+listOpen)) || !bytes.HasSuffix(body, []byte(listClose)) {
		return listing{}, errors.New("not the server's prolog, root and end")
	}
	doc := body[len(xmlProlog)+len(listOpen) : len(body)-len(listClose)]
	out := listing{Ordered: true}
	counts := map[string]int{}
	text := map[string]string{}
	digests := map[string]entryDigest{"Contents": newEntryDigest(), "CommonPrefixes": newEntryDigest()}
	previous := map[string]string{}
	var stack []string
	var value string
	values := 0
	lastOpen := ""
	textStart := 0
	for i := 0; i < len(doc); {
		lt := bytes.IndexByte(doc[i:], '<')
		if lt < 0 {
			return listing{}, errors.New("text after the last element")
		}
		lt += i
		gt := bytes.IndexByte(doc[lt:], '>')
		if gt < 0 {
			return listing{}, errors.New("unterminated tag")
		}
		gt += lt
		tag := doc[lt+1 : gt]
		closing := len(tag) > 0 && tag[0] == '/'
		name := tag
		if closing {
			name = tag[1:]
		}
		if len(name) == 0 {
			return listing{}, errors.New("an empty tag")
		}
		for _, c := range name {
			if !('A' <= c && c <= 'Z' || 'a' <= c && c <= 'z') {
				return listing{}, fmt.Errorf("a tag the server does not write: %q", tag)
			}
		}
		content := doc[textStart:lt]
		leaf := closing && lastOpen == string(name)
		if len(content) > 0 && !leaf {
			return listing{}, fmt.Errorf("text outside a leaf element before %q", tag)
		}
		if err := checkText(content); err != nil {
			return listing{}, err
		}
		i, textStart = gt+1, gt+1
		if !closing {
			parent := ""
			if len(stack) > 0 {
				parent = stack[len(stack)-1]
			}
			if !elements[parent][string(name)] {
				return listing{}, fmt.Errorf("<%s> where the server writes no such element", name)
			}
			stack = append(stack, string(name))
			lastOpen = string(name)
			switch {
			case string(name) == "Contents" || string(name) == "CommonPrefixes":
				if len(stack) != 1 {
					return listing{}, fmt.Errorf("%s below the root's children", name)
				}
				values = 0
			case len(stack) == 1:
				counts[string(name)]++
			}
			continue
		}
		if len(stack) == 0 || stack[len(stack)-1] != string(name) {
			return listing{}, fmt.Errorf("</%s> does not close the open element", name)
		}
		stack = stack[:len(stack)-1]
		lastOpen = ""
		switch {
		case len(stack) == 0 && (string(name) == "Contents" || string(name) == "CommonPrefixes"):
			if values != 1 {
				return listing{}, fmt.Errorf("a %s that does not hold exactly one entry", name)
			}
			entry, err := url.QueryUnescape(value)
			if err != nil {
				return listing{}, err
			}
			block := string(name)
			if p, seen := previous[block]; seen && entry <= p {
				out.Ordered = false
			}
			previous[block] = entry
			if out.First == "" || entry < out.First {
				out.First = entry
			}
			if entry > out.Last {
				out.Last = entry
			}
			digests[block].add(entry)
			if block == "Contents" {
				out.Objects++
			} else {
				out.Prefixes++
			}
		case len(stack) == 1 && ((string(name) == "Key" && stack[0] == "Contents") || (string(name) == "Prefix" && stack[0] == "CommonPrefixes")):
			if err := checkURLEncoded(content); err != nil {
				return listing{}, fmt.Errorf("%s: %w", name, err)
			}
			value = string(content)
			values++
		case len(stack) == 0:
			if _, seen := text[string(name)]; !seen {
				text[string(name)] = string(content)
			}
		}
	}
	if len(stack) != 0 {
		return listing{}, fmt.Errorf("unclosed %s", stack[len(stack)-1])
	}
	for _, name := range []string{"KeyCount", "IsTruncated", "EncodingType"} {
		if counts[name] != 1 {
			return listing{}, fmt.Errorf("%d %s elements", counts[name], name)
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
	if text["EncodingType"] != "url" {
		return listing{}, fmt.Errorf("EncodingType %q, not url", text["EncodingType"])
	}
	if tokens := counts["NextContinuationToken"]; tokens > 1 || (tokens == 1) != (truncated == "true") {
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

// checkURLEncoded refuses anything but the renderer's canonical
// encoding-type=url grammar.
func checkURLEncoded(b []byte) error {
	for i := 0; i < len(b); i++ {
		c := b[i]
		switch {
		case 'A' <= c && c <= 'Z', 'a' <= c && c <= 'z', '0' <= c && c <= '9',
			c == '-', c == '_', c == '.', c == '/', c == '*', c == '+':
		case c == '%' && i+2 < len(b) && isUpperHex(b[i+1]) && isUpperHex(b[i+2]):
			v := unhex(b[i+1])<<4 | unhex(b[i+2])
			if plainURL(v) || v == ' ' {
				return fmt.Errorf("%%%c%c escapes a byte the server writes as itself", b[i+1], b[i+2])
			}
			i += 2
		default:
			return fmt.Errorf("byte %q is not in the server's url encoding", c)
		}
	}
	return nil
}

func plainURL(c byte) bool {
	return 'A' <= c && c <= 'Z' || 'a' <= c && c <= 'z' || '0' <= c && c <= '9' ||
		c == '-' || c == '_' || c == '.' || c == '/' || c == '*'
}

func isUpperHex(c byte) bool { return '0' <= c && c <= '9' || 'A' <= c && c <= 'F' }

func unhex(c byte) byte {
	if c <= '9' {
		return c - '0'
	}
	return c - 'A' + 10
}

// checkText refuses leaf text the renderer could not have written: a raw C0
// control but TAB, LF and CR, or an '&' that does not open one of its
// entities.
func checkText(b []byte) error {
	for i := 0; i < len(b); i++ {
		c := b[i]
		switch {
		case c < 0x20 && c != '\t' && c != '\n' && c != '\r':
			return fmt.Errorf("raw control byte %#x in text", c)
		case c == '&':
			end := bytes.IndexByte(b[i:], ';')
			if end < 0 || !validEntity(string(b[i:i+end+1])) {
				return errors.New("an entity the server does not write")
			}
			i += end
		}
	}
	return nil
}

func validEntity(e string) bool {
	switch e {
	case "&amp;", "&lt;", "&gt;", "&quot;", "&apos;":
		return true
	}
	hex, ok := strings.CutPrefix(e, "&#x")
	hex, ok2 := strings.CutSuffix(hex, ";")
	if !ok || !ok2 || hex == "" || len(hex) > 2 || (len(hex) == 2 && hex[0] == '0') {
		return false
	}
	v, err := strconv.ParseUint(hex, 16, 8)
	return err == nil && strings.ToLower(hex) == hex && v < 0x20 && v != '\t' && v != '\n' && v != '\r'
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
