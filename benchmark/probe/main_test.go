package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"encoding/xml"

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
	out := listing{Objects: len(doc.Contents), Prefixes: len(doc.CommonPrefixes), Truncated: doc.IsTruncated, Ordered: true}
	out.Count = out.Objects + out.Prefixes
	var entries []string
	for _, c := range doc.Contents {
		entries = append(entries, c.Key)
	}
	for _, c := range doc.CommonPrefixes {
		entries = append(entries, c.Prefix)
	}
	for _, raw := range entries {
		entry, err := url.QueryUnescape(raw)
		if err != nil {
			t.Fatal(err)
		}
		if out.First == "" || entry < out.First {
			out.First = entry
		}
		if entry > out.Last {
			out.Last = entry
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

func TestParseListingAgreesWithEncodingXMLOnServerAnswers(t *testing.T) {
	cases := map[string]listing{
		// ?list-type=2&encoding-type=url&max-keys=5&start-after=d19/s24/k49999.bin
		"page-escaped.xml": {Count: 5, Objects: 5, First: "pct%2Fname", Last: "ünïcode/ключ.dat", Ordered: true},
		// ?list-type=2&encoding-type=url&max-keys=1&start-after=d00/s00/k00000.bin
		"pivot.xml": {Count: 1, Objects: 1, First: "d00/s00/k00001.bin", Last: "d00/s00/k00001.bin", Truncated: true, Ordered: true},
		// ?list-type=2&encoding-type=url&max-keys=1000&delimiter=/
		"structure-root.xml": {Count: 24, Objects: 2, Prefixes: 22, First: "d00/", Last: "ünïcode/", Ordered: true},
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
	cases := map[string]string{
		"cut short":          page[:len(page)/2],
		"KeyCount disagrees": strings.Replace(page, "<KeyCount>5</KeyCount>", "<KeyCount>6</KeyCount>", 1),
		"not url-encoded":    strings.Replace(page, "<EncodingType>url</EncodingType>", "", 1),
		"no IsTruncated":     strings.Replace(page, "<IsTruncated>false</IsTruncated>", "", 1),
		"entity in a key":    strings.Replace(page, "plus%2Bsign/a+b.txt", "plus&amp;sign", 1),
	}
	for name, body := range cases {
		if _, err := parseListing([]byte(body)); err == nil {
			t.Errorf("%s: parsed", name)
		}
	}
}

func TestMismatchNamesWhatDiffersIncludingOrder(t *testing.T) {
	page := string(testdata(t, "page-escaped.xml"))
	first := "<Contents><Key>pct%252Fname</Key>"
	second := "<Contents><Key>plus%2Bsign/a+b.txt</Key>"
	swapped := strings.Replace(strings.Replace(page, first, "\x00", 1), second, first, 1)
	swapped = strings.Replace(swapped, "\x00", second, 1)
	got, err := parseListing([]byte(swapped))
	if err != nil {
		t.Fatal(err)
	}
	want := expectation{Count: 5, Objects: 5, First: "pct%2Fname", Last: "ünïcode/ключ.dat"}
	if m := mismatch(want, got); m != "ordered want true got false" {
		t.Errorf("swapped page: %q", m)
	}
	want.Truncated, want.Last = true, "zzz"
	if m := mismatch(want, got); !strings.Contains(m, "last") || !strings.Contains(m, "truncated") {
		t.Errorf("two differences, got %q", m)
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
		Expect: expectation{Count: count, Objects: count, First: "a", Last: "b"}}
}

func TestParsePlanRefusesAPlanThatCannotBeTrusted(t *testing.T) {
	header := planHeader{Schema: planSchema, Counts: map[string]int{"worker_page": 1}}
	if _, err := parsePlan(planBytes(t, header, page("p1", "x", 3))); err != nil {
		t.Fatalf("a good plan: %v", err)
	}
	pivotAsPage := page("p1", "x", 1)
	pivotAsPage.MaxKeys = 1
	tampered := header
	tampered.BodySHA256 = strings.Repeat("0", 64)
	cases := map[string][]byte{
		"body digest":      planBytes(t, tampered, page("p1", "x", 3)),
		"shape vs syntax":  planBytes(t, header, pivotAsPage),
		"duplicate id":     planBytes(t, planHeader{Schema: planSchema}, page("p1", "x", 3), page("p1", "y", 3)),
		"header count":     planBytes(t, header, page("p1", "x", 3), page("p2", "y", 3)),
		"impossible count": planBytes(t, header, page("p1", "x", 1001)),
		"unknown field":    []byte(strings.Replace(string(planBytes(t, header, page("p1", "x", 3))), `"schema"`, `"extra":1,"schema"`, 1)),
	}
	for name, raw := range cases {
		if _, err := parsePlan(raw); err == nil {
			t.Errorf("%s: accepted", name)
		}
	}
}

func newProber(t *testing.T, endpoint string, concurrency int) *prober {
	t.Helper()
	o := &options{endpoint: endpoint, bucket: "b", concurrency: concurrency, timeout: 5 * time.Second}
	return &prober{
		o:        o,
		client:   &http.Client{Transport: &http.Transport{MaxIdleConnsPerHost: concurrency + 1}, Timeout: o.timeout},
		start:    time.Now(),
		requests: bufio.NewWriter(&bytes.Buffer{}),
	}
}

func TestAFailedRequestIsRecordedOnceAndNotRetried(t *testing.T) {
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
		}
	}))
	defer server.Close()
	p := newProber(t, server.URL, 1)
	r := p.do(page("p", "503", 0))
	if r.ErrorKind != "status" || r.Status != 503 || r.ServerError != "response_count_exhausted" || hits.Load() != 1 {
		t.Errorf("503: %+v after %d hits", r, hits.Load())
	}
	r = p.do(page("p", "short", 0))
	if r.ErrorKind != "short_read" || hits.Load() != 2 {
		t.Errorf("short body: %+v after %d hits", r, hits.Load())
	}
	server.Close()
	r = p.do(page("p", "gone", 0))
	if r.Error == "" || r.Match {
		t.Errorf("closed server: %+v", r)
	}
}

func TestMeanConcurrencyIsTheTimeAverageInsideTheWindow(t *testing.T) {
	records := []*record{
		{SendNs: 0, LastByteNs: 100},  // whole window
		{SendNs: 50, LastByteNs: 150}, // half inside
		{SendNs: 200, LastByteNs: 300},
	}
	if got := meanConcurrency(records, 0, 100); got != 1.5 {
		t.Errorf("got %v, want 1.5", got)
	}
	values := []float64{5, 1, 4, 2, 3}
	if s := summarise(values); s.Median != 3 || s.P99 != 5 || s.Min != 1 || s.Mean != 3 {
		t.Errorf("summary %+v", s)
	}
}

// TestAStageSeparatesWarmUpAndKeepsItsConcurrency drives the run loop against
// a stand-in that holds every answer 10 ms. It checks the probe's own
// bookkeeping (warm-up excluded, every request matched, the target held), not
// any server.
func TestAStageSeparatesWarmUpAndKeepsItsConcurrency(t *testing.T) {
	body := testdata(t, "pivot.xml")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(10 * time.Millisecond)
		_, _ = w.Write(body)
	}))
	defer server.Close()
	pivot := planRequest{ID: "q", Shape: "pivot_probe", StartAfter: "d00/s00/k00000.bin", MaxKeys: 1,
		Expect: expectation{Count: 1, Objects: 1, First: "d00/s00/k00001.bin", Last: "d00/s00/k00001.bin", Truncated: true}}
	pl := &plan{Requests: map[string][]planRequest{"pivot_probe": {pivot}}}
	seq, err := newSequence(pl, "pivot_probe", nil)
	if err != nil {
		t.Fatal(err)
	}
	p := newProber(t, server.URL, 4)
	stage := p.runStage("pivot_probe", "concurrent", 4, 100*time.Millisecond, 400*time.Millisecond, seq)
	all := stage.All
	if all.Count < 80 || all.Errors != 0 || all.Mismatches != 0 {
		t.Errorf("stage %+v", all)
	}
	if stage.AchievedMean < 3.5 || stage.AchievedMean > 4.0001 {
		t.Errorf("achieved %v in flight, target 4", stage.AchievedMean)
	}
	if all.LatencyMs.Min < 10 {
		t.Errorf("a request beat the stand-in's 10 ms hold: %+v", all.LatencyMs)
	}
	if stage.StopNs-stage.StartNs != int64(400*time.Millisecond) {
		t.Errorf("measured window %d ns", stage.StopNs-stage.StartNs)
	}
}
