package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"encoding/xml"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// referenceListing parses with encoding/xml: slow, but nobody's hand-written
// scanner. The testdata are answers of the released replay server (v0.6.0)
// to the requests named in each test.
func referenceListing(t *testing.T, body []byte) listing {
	t.Helper()
	var doc struct {
		KeyCount       int                       `xml:"KeyCount"`
		IsTruncated    bool                      `xml:"IsTruncated"`
		Contents       []struct{ Key string }    `xml:"Contents"`
		CommonPrefixes []struct{ Prefix string } `xml:"CommonPrefixes"`
	}
	if err := xml.Unmarshal(body, &doc); err != nil {
		t.Fatal(err)
	}
	var objects, prefixes []string
	for _, c := range doc.Contents {
		objects = append(objects, unescape(t, c.Key))
	}
	for _, c := range doc.CommonPrefixes {
		prefixes = append(prefixes, unescape(t, c.Prefix))
	}
	return expected(objects, prefixes, doc.IsTruncated)
}

func unescape(t *testing.T, s string) string {
	t.Helper()
	v, err := url.QueryUnescape(s)
	if err != nil {
		t.Fatal(err)
	}
	return v
}

// expected is the listing a page of these entries is, computed without the
// scanner.
func expected(objects, prefixes []string, truncated bool) listing {
	out := listing{Objects: len(objects), Prefixes: len(prefixes), Count: len(objects) + len(prefixes), Truncated: truncated, Ordered: true}
	od, pd := newEntryDigest(), newEntryDigest()
	for _, o := range objects {
		od.add(o)
	}
	for _, p := range prefixes {
		pd.add(p)
	}
	out.ObjectsSHA256, out.PrefixesSHA256 = od.hex(), pd.hex()
	for _, e := range append(append([]string{}, objects...), prefixes...) {
		if out.First == "" || e < out.First {
			out.First = e
		}
		if e > out.Last {
			out.Last = e
		}
	}
	return out
}

func testdata(t *testing.T, name string) []byte {
	t.Helper()
	body, err := os.ReadFile(filepath.Join("testdata", name))
	if err != nil {
		t.Fatal(err)
	}
	return body
}

func asExpectation(l listing) expectation {
	return expectation{Count: l.Count, Objects: l.Objects, Prefixes: l.Prefixes, First: l.First, Last: l.Last,
		Truncated: l.Truncated, ObjectsSHA256: l.ObjectsSHA256, PrefixesSHA256: l.PrefixesSHA256}
}

func TestParseListingAgreesWithEncodingXMLOnServerAnswers(t *testing.T) {
	dirs := []string{}
	for _, d := range []string{"d00", "d01", "d02", "d03", "d04", "d05", "d06", "d07", "d08", "d09",
		"d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18", "d19", "plus+sign", "ünïcode"} {
		dirs = append(dirs, d+"/")
	}
	cases := map[string]listing{
		// ?list-type=2&encoding-type=url&max-keys=5&start-after=d19/s24/k49999.bin
		"page-escaped.xml": expected([]string{"pct%2Fname", "plus+sign/a b.txt", "plus+sign/c&d<e>.txt",
			"top level object.txt", "ünïcode/ключ.dat"}, nil, false),
		// ?list-type=2&encoding-type=url&max-keys=1&start-after=d00/s00/k00000.bin
		"pivot.xml": expected([]string{"d00/s00/k00001.bin"}, nil, true),
		// ?list-type=2&encoding-type=url&max-keys=1000&delimiter=/
		"structure-root.xml": expected([]string{"pct%2Fname", "top level object.txt"}, dirs, false),
	}
	for name, want := range cases {
		body := testdata(t, name)
		got, err := parseListing(body)
		if err != nil {
			t.Fatalf("%s: %v", name, err)
		}
		if got != want {
			t.Errorf("%s: got %+v, want %+v", name, got, want)
		}
		if ref := referenceListing(t, body); ref != got {
			t.Errorf("%s: scanner %+v disagrees with encoding/xml %+v", name, got, ref)
		}
	}
}

func TestParseListingRefusesWhatItCannotPlace(t *testing.T) {
	page := string(testdata(t, "page-escaped.xml"))
	pivot := string(testdata(t, "pivot.xml"))
	cases := map[string]string{
		"cut short":            page[:len(page)/2],
		"KeyCount disagrees":   strings.Replace(page, "<KeyCount>5</KeyCount>", "<KeyCount>6</KeyCount>", 1),
		"KeyCount repeated":    strings.Replace(page, "<KeyCount>5</KeyCount>", "<KeyCount>5</KeyCount><KeyCount>5</KeyCount>", 1),
		"not url-encoded":      strings.Replace(page, "<EncodingType>url</EncodingType>", "", 1),
		"no IsTruncated":       strings.Replace(page, "<IsTruncated>false</IsTruncated>", "", 1),
		"entity in a key":      strings.Replace(page, "plus%2Bsign/a+b.txt", "plus&amp;sign", 1),
		"two keys in one":      strings.Replace(page, "<Key>pct%252Fname</Key>", "<Key>a</Key><Key>b</Key>", 1),
		"unbalanced Contents":  strings.Replace(page, "</Contents>", "", 1),
		"truncated, no token":  strings.Replace(pivot, "<NextContinuationToken>AGQwMC9zMDAvazAwMDAxLmJpbhXe9-k</NextContinuationToken>", "", 1),
		"token, not truncated": strings.Replace(page, "<KeyCount>", "<NextContinuationToken>x</NextContinuationToken><KeyCount>", 1),
		"two documents":        page + page,
	}
	for name, body := range cases {
		if _, err := parseListing([]byte(body)); err == nil {
			t.Errorf("%s: parsed", name)
		}
	}
}

func TestTheScannerRefusesFormsTheServerNeverWrites(t *testing.T) {
	root := string(testdata(t, "structure-root.xml"))
	mutations := map[string]string{
		"comment splitting a prefix": strings.Replace(root, "<Prefix>d07/</Prefix>", "<Prefix>d07/<!--split-->z</Prefix>", 1),
		"CDATA inside a prefix":      strings.Replace(root, "<Prefix>d07/</Prefix>", "<Prefix>d07/<![CDATA[z]]></Prefix>", 1),
		"a second Prefix with tag whitespace": strings.Replace(root, "<Prefix>d07/</Prefix>",
			"<Prefix>d07/</Prefix><Prefix\n>d07z/</Prefix\n>", 1),
		"an attribute":              strings.Replace(root, "<KeyCount>", `<KeyCount a="1">`, 1),
		"a self-closing element":    strings.Replace(root, "<Delimiter>/</Delimiter>", "<Delimiter/>", 1),
		"text beside an element":    strings.Replace(root, "<CommonPrefixes><Prefix>d07/", "<CommonPrefixes>x<Prefix>d07/", 1),
		"a processing instruction":  strings.Replace(root, "<KeyCount>", "<?pi x?><KeyCount>", 1),
		"whitespace after the root": root + "\n",
		"an element the server does not write": strings.Replace(root, "<CommonPrefixes><Prefix>d07/</Prefix>",
			"<CommonPrefixes><Prefix>d07/</Prefix><Foo>x</Foo>", 1),
		"a Prefix under Contents": strings.Replace(root, "<Key>pct%252Fname</Key>",
			"<Key>pct%252Fname</Key><Prefix>x</Prefix>", 1),
		"a malformed entity in Name": strings.Replace(root, "<Name>probe-demo</Name>", "<Name>probe&demo</Name>", 1),
	}
	for name, body := range mutations {
		if body == root {
			t.Fatalf("%s: the mutation did not apply", name)
		}
		if got, err := parseListing([]byte(body)); err == nil {
			t.Errorf("%s: parsed as %+v", name, got)
		}
	}
	// Each of the first two is a different listing to a conforming parser,
	// which is why accepting them would have been a false match.
	for _, name := range []string{"comment splitting a prefix", "CDATA inside a prefix"} {
		if ref := referenceListing(t, []byte(mutations[name])); ref.PrefixesSHA256 == mustParse(t, root).PrefixesSHA256 {
			t.Errorf("%s: encoding/xml reads it as the true answer", name)
		}
	}
}

func mustParse(t *testing.T, body string) listing {
	t.Helper()
	got, err := parseListing([]byte(body))
	if err != nil {
		t.Fatal(err)
	}
	return got
}

// A key must be in the renderer's canonical url encoding: anything else is a
// protocol error before it reaches the decoder, including forms a conforming
// XML reader would decode into a different key.
func TestKeysOutsideTheServersURLEncodingAreRefused(t *testing.T) {
	page := string(testdata(t, "page-escaped.xml"))
	mutations := map[string]string{
		"a raw CR":                 strings.Replace(page, "top+level+object.txt", "top\rlevel+object.txt", 1),
		"a raw space":              strings.Replace(page, "top+level+object.txt", "top level+object.txt", 1),
		"lower-case hex":           strings.Replace(page, "plus%2Bsign/a+b.txt", "plus%2bsign/a+b.txt", 1),
		"an escaped plain byte":    strings.Replace(page, "top+level+object.txt", "%74op+level+object.txt", 1),
		"a truncated escape":       strings.Replace(page, "pct%252Fname", "pct%2", 1),
		"an entity in a key":       strings.Replace(page, "plus%2Bsign/a+b.txt", "plus&amp;sign", 1),
		"a raw control in an ETag": strings.Replace(page, "&quot;0000000000000000000000000000c355", "&quot;\x01", 1),
	}
	for name, body := range mutations {
		if body == page {
			t.Fatalf("%s: the mutation did not apply", name)
		}
		if got, err := parseListing([]byte(body)); err == nil {
			t.Errorf("%s: parsed as %+v", name, got)
		}
	}
}

// Every corruption here keeps the count, the first and the last entry, so
// only the entry digests and the order check can catch it.
func TestTheKnownAnswerCatchesEveryInteriorCorruption(t *testing.T) {
	root := string(testdata(t, "structure-root.xml"))
	want, err := parseListing([]byte(root))
	if err != nil {
		t.Fatal(err)
	}
	expect := asExpectation(want)
	corruptions := map[string]string{
		"substitution":             strings.Replace(root, "<Prefix>d07/</Prefix>", "<Prefix>d06z/</Prefix>", 1),
		"omission and duplication": strings.Replace(root, "<Prefix>d07/</Prefix>", "<Prefix>d06/</Prefix>", 1),
		"object and prefix exchanged": strings.Replace(strings.Replace(root,
			"<Contents><Key>pct%252Fname</Key>", "<Contents><Key>d05/</Key>", 1),
			"<CommonPrefixes><Prefix>d05/</Prefix>", "<CommonPrefixes><Prefix>pct%252Fname</Prefix>", 1),
		"reordered": strings.Replace(strings.Replace(strings.Replace(root, "<Prefix>d07/</Prefix>", "\x00", 1),
			"<Prefix>d08/</Prefix>", "<Prefix>d07/</Prefix>", 1), "\x00", "<Prefix>d08/</Prefix>", 1),
	}
	for name, body := range corruptions {
		got, err := parseListing([]byte(body))
		if err != nil {
			t.Fatalf("%s: %v", name, err)
		}
		if got.Count != want.Count || got.First != want.First || got.Last != want.Last {
			t.Fatalf("%s: the corruption is not interior: %+v", name, got)
		}
		if m := mismatch(expect, got); m == "" {
			t.Errorf("%s: accepted as a match", name)
		}
	}
	if m := mismatch(expect, want); m != "" {
		t.Errorf("the true answer mismatches: %s", m)
	}
}

func testDesign() design {
	return design{
		TargetConcurrency: 4,
		Phases:            []phaseDesign{{Name: "worker_page", Mix: map[string]int{"worker_page": 1}}},
		Loads:             []string{"serial", "half", "target"},
		WarmupS:           0.1,
		DurationS:         map[string]map[string]float64{"worker_page": {"serial": 0.2, "half": 0.2, "target": 0.4}},
		StartStaggerMs:    20,
		MinObservations:   1,
		ConnectionPolicy:  connectionPolicy,
		SizedFor:          json.RawMessage(`{"deadlines_ms":{"worker_page":85}}`),
	}
}

func planBytes(t *testing.T, header planHeader, requests ...planRequest) []byte {
	t.Helper()
	var body bytes.Buffer
	for _, r := range requests {
		line, _ := json.Marshal(r)
		body.Write(append(line, '\n'))
	}
	if header.BodySHA256 == "" {
		header.BodySHA256 = sha256Hex(body.Bytes())
	}
	head, _ := json.Marshal(header)
	return append(append(head, '\n'), body.Bytes()...)
}

func page(id, startAfter string, count int) planRequest {
	return planRequest{ID: id, Shape: "worker_page", StartAfter: startAfter, MaxKeys: 1000,
		Expect: expectation{Count: count, Objects: count, First: "a", Last: "b",
			ObjectsSHA256: strings.Repeat("0", 64), PrefixesSHA256: strings.Repeat("0", 64)}}
}

// TestTheGeneratorsPlanParses reads a plan the Python generator wrote
// (benchmark/tests/test_replay_probe.py keeps it equal to what the generator
// writes now), so a field one side adds and the other refuses fails here.
func TestTheGeneratorsPlanParses(t *testing.T) {
	pl, err := parsePlan(testdata(t, "generated-plan.jsonl"))
	if err != nil {
		t.Fatal(err)
	}
	if len(pl.Requests["structure_probe"]) != 3 || pl.Header.Design.DurationS["mixed"]["serial"] <= 0 {
		t.Errorf("plan %+v", pl.Header)
	}
}

func TestParsePlanRefusesAPlanThatCannotBeTrusted(t *testing.T) {
	header := planHeader{Schema: planSchema, Counts: map[string]int{"worker_page": 1}, Design: testDesign()}
	if _, err := parsePlan(planBytes(t, header, page("p1", "x", 3))); err != nil {
		t.Fatalf("a good plan: %v", err)
	}
	pivotAsPage := page("p1", "x", 1)
	pivotAsPage.MaxKeys = 1
	tampered := header
	tampered.BodySHA256 = strings.Repeat("0", 64)
	noSerial := header
	noSerial.Design.Loads = []string{"half", "target"}
	needsPivots := header
	needsPivots.Design.Phases = []phaseDesign{{Name: "mixed", Mix: map[string]int{"worker_page": 1, "pivot_probe": 1}}}
	otherPolicy := header
	otherPolicy.Design.ConnectionPolicy = "re-send on a dead connection"
	longStagger := header
	longStagger.Design.StartStaggerMs = 150 // longer than the 0.1 s warm-up
	nul := page("p1", "x\x00y", 3)
	cases := map[string][]byte{
		"body digest":          planBytes(t, tampered, page("p1", "x", 3)),
		"shape vs syntax":      planBytes(t, header, pivotAsPage),
		"duplicate id":         planBytes(t, planHeader{Schema: planSchema, Design: testDesign()}, page("p1", "x", 3), page("p1", "y", 3)),
		"header count":         planBytes(t, header, page("p1", "x", 3), page("p2", "y", 3)),
		"impossible count":     planBytes(t, header, page("p1", "x", 1001)),
		"no serial load":       planBytes(t, noSerial, page("p1", "x", 3)),
		"mix without pool":     planBytes(t, needsPivots, page("p1", "x", 3)),
		"another policy":       planBytes(t, otherPolicy, page("p1", "x", 3)),
		"stagger past warm-up": planBytes(t, longStagger, page("p1", "x", 3)),
		"NUL in an anchor":     planBytes(t, header, nul),
		"unknown field":        []byte(strings.Replace(string(planBytes(t, header, page("p1", "x", 3))), `"schema"`, `"extra":1,"schema"`, 1)),
	}
	for name, raw := range cases {
		if _, err := parsePlan(raw); err == nil {
			t.Errorf("%s: accepted", name)
		}
	}
}

func newProber(t *testing.T, endpoint string, d design) *prober {
	t.Helper()
	u, err := url.Parse(endpoint)
	if err != nil {
		t.Fatal(err)
	}
	return &prober{
		o:        &options{endpoint: endpoint, bucket: "b", timeout: 5 * time.Second},
		plan:     &plan{Header: planHeader{Design: d}},
		host:     u.Host,
		path:     "/b",
		conns:    make([]*conn, d.TargetConcurrency),
		start:    time.Now(),
		requests: bufio.NewWriter(&bytes.Buffer{}),
	}
}

func TestAFailedRequestIsRecordedOnceAndNeverResent(t *testing.T) {
	var hits atomic.Int64
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		hits.Add(1)
		switch r.URL.Query().Get("start-after") {
		case "503":
			w.Header().Set("x-swath-replay-error", "response_count_exhausted")
			w.WriteHeader(http.StatusServiceUnavailable)
		case "short":
			w.Header().Set("Content-Length", "1000")
			w.WriteHeader(http.StatusOK)
			_, _ = w.Write([]byte("<ListBucketResult>"))
		case "drop":
			// A reused connection that dies before answering: net/http's
			// client would re-send this request; the probe must not.
			c, _, _ := w.(http.Hijacker).Hijack()
			_ = c.Close()
		}
	}))
	defer server.Close()
	p := newProber(t, server.URL, testDesign())
	r := p.do(0, page("p", "503", 0))
	if r.ErrorKind != "status" || r.Status != 503 || r.ServerError != "response_count_exhausted" || hits.Load() != 1 || !r.NewConnection {
		t.Errorf("503: %+v after %d hits", r, hits.Load())
	}
	r = p.do(0, page("p", "drop", 0))
	if r.Error == "" || r.NewConnection || hits.Load() != 2 {
		t.Errorf("dropped on a reused connection: %+v after %d hits", r, hits.Load())
	}
	r = p.do(0, page("p", "short", 0))
	if r.ErrorKind != "short_read" || !r.NewConnection || hits.Load() != 3 {
		t.Errorf("short body: %+v after %d hits", r, hits.Load())
	}
	server.Close()
	r = p.do(0, page("p", "gone", 0))
	if r.Error == "" || r.Match {
		t.Errorf("closed server: %+v", r)
	}
}

// A worker's first connection is expected wherever it opens; only a later
// one is a reopening, a failed dial opens nothing, and a worker that missed a
// run is counted apart.
func TestConnectionsAreAccountedPerWorker(t *testing.T) {
	warm := []*record{
		{Worker: 0, FailedDial: true}, {Worker: 0, FailedDial: true}, {Worker: 0, FailedDial: true},
		{Worker: 0, NewConnection: true}, // its first
		{Worker: 0},
	}
	measured := []*record{
		{Worker: 0, NewConnection: true}, // a genuine reopening
		{Worker: 1, NewConnection: true}, // missed the warm-up: its first, not a reopening
	}
	reopened, failed, withoutWarmup, notMeasured := connectionAccount(4, warm, measured)
	if reopened != 1 || failed != 3 || withoutWarmup != 3 || notMeasured != 2 {
		t.Errorf("reopened %d, failed dials %d, without warm-up %d, not measured %d", reopened, failed, withoutWarmup, notMeasured)
	}
}

// Refused dials against a stopped server, then the first connection, then a
// reopening after the server closes it: three failed dials, one reopening.
func TestAFailedDialOpensNothing(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	address := listener.Addr().String()
	_ = listener.Close() // nothing listens: dials are refused
	p := newProber(t, "http://"+address, testDesign())
	body := string(testdata(t, "pivot.xml"))
	listed, _ := parseListing([]byte(body))
	pivot := planRequest{ID: "q", Shape: "pivot_probe", StartAfter: "x", MaxKeys: 1, Expect: asExpectation(listed)}
	var records []*record
	for i := 0; i < 3; i++ {
		r := p.do(0, pivot)
		if !r.FailedDial || r.NewConnection || r.ConnectedNs != 0 || r.ErrorKind != "refused" {
			t.Fatalf("refused dial: %+v", r)
		}
		records = append(records, r)
	}
	listener, err = net.Listen("tcp", address)
	if err != nil {
		t.Skipf("the port was taken meanwhile: %v", err)
	}
	defer listener.Close()
	answer := fmt.Sprintf("HTTP/1.1 200 OK\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s", len(body), body)
	go func() {
		for {
			c, err := listener.Accept()
			if err != nil {
				return
			}
			go func() {
				defer c.Close()
				// Answer once and close: the next request must reopen.
				if _, err := http.ReadRequest(bufio.NewReader(c)); err == nil {
					_, _ = io.WriteString(c, answer)
				}
			}()
		}
	}()
	for i := 0; i < 2; i++ {
		r := p.do(0, pivot)
		if !r.Match || !r.NewConnection || r.FailedDial || r.ConnectedNs == 0 {
			t.Fatalf("connected request %d: %+v", i, r)
		}
		records = append(records, r)
	}
	reopened, failed, _, _ := connectionAccount(1, records, nil)
	if failed != 3 || reopened != 1 {
		t.Errorf("failed dials %d, reopened %d; want 3 and 1", failed, reopened)
	}
}

func TestMeanConcurrencyCountsEveryIntervalInsideTheWindow(t *testing.T) {
	records := []*record{
		{SendNs: -50, LastByteNs: 50}, // sent before the window, half inside
		{SendNs: 0, LastByteNs: 100},  // whole window
		{SendNs: 50, LastByteNs: 150}, // half inside
		{SendNs: 200, LastByteNs: 300},
	}
	if got := meanConcurrency(records, 0, 100); got != 2 {
		t.Errorf("got %v, want 2", got)
	}
	values := []float64{5, 1, 4, 2, 3}
	if s := summarise(values); s.Median != 3 || s.P99 != 5 || s.Min != 1 || s.Mean != 3 {
		t.Errorf("summary %+v", s)
	}
}

// TestAStageIsDrainedAtBothBoundaries drives one stage against a stand-in
// that holds every answer 10 ms. It checks the probe's own bookkeeping, not
// any server: the warm-up is drained before the start boundary, nothing
// measured is sent before it or answered after the end boundary, the
// boundaries carry timestamped CPU readings, and the target is held.
func TestAStageIsDrainedAtBothBoundaries(t *testing.T) {
	body := testdata(t, "pivot.xml")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/metrics" {
			// A slow scrape: it must not land inside the CPU window.
			time.Sleep(300 * time.Millisecond)
			_, _ = w.Write([]byte(`{"meters":[]}`))
			return
		}
		time.Sleep(10 * time.Millisecond)
		_, _ = w.Write(body)
	}))
	defer server.Close()
	listed, err := parseListing(body)
	if err != nil {
		t.Fatal(err)
	}
	pivot := planRequest{ID: "q", Shape: "pivot_probe", StartAfter: "d00/s00/k00000.bin", MaxKeys: 1, Expect: asExpectation(listed)}
	d := testDesign()
	d.Phases = []phaseDesign{{Name: "pivot_probe", Mix: map[string]int{"pivot_probe": 1}}}
	d.DurationS = map[string]map[string]float64{"pivot_probe": {"serial": 0.2, "half": 0.2, "target": 0.4}}
	p := newProber(t, server.URL, d)
	p.o.metricsURL = server.URL + "/metrics"
	p.o.procStat = ""
	p.plan.Requests = map[string][]planRequest{"pivot_probe": {pivot}}
	seq := newSequence(p.plan, map[string]int{"pivot_probe": 1})
	stage := p.runStage(d.Phases[0], "target", seq)
	all := stage.All
	if all.Count < 80 || all.Errors != 0 || all.Mismatches != 0 || all.NewConnections != 0 {
		t.Errorf("stage %+v", all)
	}
	if stage.Warmup.NewConnections != 4 || stage.Sent["pivot_probe"] != stage.Run.Count || stage.Run.Count < all.Count {
		t.Errorf("warm-up %+v, sent %v, run %+v", stage.Warmup, stage.Sent, stage.Run)
	}
	if stage.ReopenedConnections != 0 || stage.WorkersWithoutWarmup != 0 || stage.WorkersNotMeasured != 0 {
		t.Errorf("connections %+v", stage)
	}
	if stage.AchievedMean < 3.5 || stage.AchievedMean > 4.0001 {
		t.Errorf("achieved %v in flight, target 4", stage.AchievedMean)
	}
	if stage.StopNs-stage.StartNs != int64(400*time.Millisecond) {
		t.Errorf("measured window %d ns", stage.StopNs-stage.StartNs)
	}
	open, end := stage.AtStart, stage.AtEnd
	if open.CPUSeconds == nil || end.CPUSeconds == nil || open.Server == nil || end.Server == nil {
		t.Fatalf("boundaries %+v %+v", open, end)
	}
	// The opening scrape ends before the CPU baseline; the closing one starts
	// after the closing CPU reading; the CPU window is the load, not the scrapes.
	if open.Server.EndNs > open.CPUAtNs || end.Server.StartNs < end.CPUAtNs {
		t.Errorf("scrapes inside the CPU window: %+v %+v", open.Server, end.Server)
	}
	if open.Server.EndNs-open.Server.StartNs < int64(300*time.Millisecond) {
		t.Errorf("the stand-in's scrape delay did not happen: %+v", open.Server)
	}
	window := end.CPUAtNs - open.CPUAtNs
	load := stage.DrainedNs - stage.StartNs
	if open.CPUAtNs > stage.StartNs || end.CPUAtNs < stage.DrainedNs || window-load > int64(20*time.Millisecond) {
		t.Errorf("CPU window %d ns around a %d ns stage", window, load)
	}
	for _, c := range p.conns {
		if c != nil {
			t.Error("a connection outlived its stage")
		}
	}
}

// rawServer answers every request on one connection with the given bytes.
func rawServer(t *testing.T, answer string) string {
	t.Helper()
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = listener.Close() })
	go func() {
		for {
			c, err := listener.Accept()
			if err != nil {
				return
			}
			go func() {
				defer c.Close()
				br := bufio.NewReader(c)
				for {
					if _, err := http.ReadRequest(br); err != nil {
						return
					}
					_, _ = io.WriteString(c, answer)
				}
			}()
		}
	}()
	return "http://" + listener.Addr().String()
}

func TestFramingOtherThanTheServersIsAProtocolError(t *testing.T) {
	body := string(testdata(t, "pivot.xml"))
	listed, _ := parseListing([]byte(body))
	pivot := planRequest{ID: "q", Shape: "pivot_probe", StartAfter: "x", MaxKeys: 1, Expect: asExpectation(listed)}
	good := fmt.Sprintf("HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s", len(body), body)
	cases := map[string]string{
		"length and chunked": "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nTransfer-Encoding: chunked\r\n\r\n" +
			fmt.Sprintf("%x\r\n%s\r\n0\r\n\r\n", len(body), body),
		"bytes after the body": good + "EXTRA",
		"a bare LF between headers": fmt.Sprintf("HTTP/1.1 200 OK\r\nContent-Length: %d\nTransfer-Encoding: chunked\r\n\r\n%s",
			len(body), body),
		"a folded header":               fmt.Sprintf("HTTP/1.1 200 OK\r\nContent-Length: %d\r\nX-A: b\r\n c\r\n\r\n%s", len(body), body),
		"a header block ended by LF LF": fmt.Sprintf("HTTP/1.1 200 OK\r\nContent-Length: %d\n\n%s", len(body), body),
		"no length":                     "HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + fmt.Sprintf("%x\r\n%s\r\n0\r\n\r\n", len(body), body),
	}
	if r := newProber(t, rawServer(t, good), testDesign()).do(0, pivot); !r.Match {
		t.Fatalf("the server's own framing: %+v", r)
	}
	for name, answer := range cases {
		p := newProber(t, rawServer(t, answer), testDesign())
		r := p.do(0, pivot)
		if r.ErrorKind != "protocol" || r.Match || p.conns[0] != nil {
			t.Errorf("%s: %+v", name, r)
		}
	}
}

// Bytes that arrive after a complete answer, once the probe has read it, are
// found before the connection is reused and when the stage closes it.
func TestLateUnsolicitedBytesAreFoundBeforeReuseAndAtClose(t *testing.T) {
	body := string(testdata(t, "pivot.xml"))
	listed, _ := parseListing([]byte(body))
	pivot := planRequest{ID: "q", Shape: "pivot_probe", StartAfter: "x", MaxKeys: 1, Expect: asExpectation(listed)}
	good := fmt.Sprintf("HTTP/1.1 200 OK\r\nContent-Length: %d\r\n\r\n%s", len(body), body)
	late := func(t *testing.T) string {
		listener, err := net.Listen("tcp", "127.0.0.1:0")
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = listener.Close() })
		go func() {
			c, err := listener.Accept()
			if err != nil {
				return
			}
			defer c.Close()
			br := bufio.NewReader(c)
			for {
				if _, err := http.ReadRequest(br); err != nil {
					return
				}
				_, _ = io.WriteString(c, good)
				time.Sleep(20 * time.Millisecond)
				_, _ = io.WriteString(c, "EXTRA")
			}
		}()
		return "http://" + listener.Addr().String()
	}
	p := newProber(t, late(t), testDesign())
	if r := p.do(0, pivot); !r.Match {
		t.Fatalf("first answer: %+v", r)
	}
	time.Sleep(100 * time.Millisecond)
	if r := p.do(0, pivot); r.ErrorKind != "protocol" || !strings.Contains(r.Error, "idle connection") || p.conns[0] != nil {
		t.Errorf("reuse after unsolicited bytes: %+v", r)
	}
	q := newProber(t, late(t), testDesign())
	if r := q.do(0, pivot); !r.Match {
		t.Fatalf("first answer: %+v", r)
	}
	time.Sleep(100 * time.Millisecond)
	if found := q.closeAll(); found != 1 {
		t.Errorf("stage close found %d connections with unsolicited bytes, want 1", found)
	}
}

func TestATimeoutIsATimeoutAtEveryStep(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer listener.Close()
	go func() {
		for {
			c, err := listener.Accept()
			if err != nil {
				return
			}
			// Half a header block, then silence.
			_, _ = io.WriteString(c, "HTTP/1.1 200 OK\r\nContent-Le")
			defer c.Close()
		}
	}()
	p := newProber(t, "http://"+listener.Addr().String(), testDesign())
	p.o.timeout = 200 * time.Millisecond
	if r := p.do(0, page("p", "x", 0)); r.ErrorKind != "timeout" {
		t.Errorf("a stalled header block: %+v", r)
	}
}
