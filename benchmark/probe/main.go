// Command replay-probe is the study's client-side known-answer check for the
// replay instrument.
//
// It sends ListObjectsV2 requests of each shape the replay server prices
// (worker pages, pivot probes, structure probes) from a plan whose every
// answer is known in advance. The plan's header freezes the run: its phases
// (each a shape mix), and for every phase three loads in order (one request at
// a time, half the target concurrency, the target), each a warm-up that is
// recorded, drained and excluded, then a measured stage. Workers are closed
// loops, each on its own keep-alive connection, started staggered.
//
// It records one line per request: when it was sent, when a new connection
// (if any) was established, when the request was written, when the first and
// last byte arrived (monotonic clock), the HTTP status, what the answer held,
// and whether that matched the plan, entry by entry. It never re-sends: a
// 5xx, a refused or reset connection, a short read or a wrong answer is a
// line saying so. At each measured stage's start and end, with nothing in
// flight, it reads its own CPU time, the host's per-CPU counters and
// (optionally) the server's raw metrics document, so the server's meters and
// the client's clock cover the same intervals.
//
// The study owns this program because Varve builds the server it measures;
// it shares no code with the server or with Swath.
//
// Usage:
//
//	replay-probe -endpoint URL -bucket NAME -plan FILE -out DIR
//	  [-plan-sha256 HEX] [-metrics-url URL] [-proc-stat PATH]
//	  [-timeout 60s] [-sample-interval 100ms]
//
// It writes requests.jsonl, inflight.jsonl and summary.json into -out, which
// must not exist yet. Exit 0 means every stage ran; errors and mismatches are
// data in the output, not a failed run. Exit 2 is a bad command line or plan,
// exit 1 a failure to write the output.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"math"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

const summarySchema = "s3-listing-study/replay-probe-summary/2"

type options struct {
	endpoint       string
	bucket         string
	planPath       string
	planSHA256     string
	out            string
	metricsURL     string
	procStat       string
	timeout        time.Duration
	sampleInterval time.Duration
}

func parseOptions(args []string) (*options, error) {
	fs := flag.NewFlagSet("replay-probe", flag.ContinueOnError)
	o := &options{}
	fs.StringVar(&o.endpoint, "endpoint", "", "replay endpoint, e.g. http://127.0.0.1:19090")
	fs.StringVar(&o.bucket, "bucket", "", "bucket the server answers for")
	fs.StringVar(&o.planPath, "plan", "", "plan file (JSON lines)")
	fs.StringVar(&o.planSHA256, "plan-sha256", "", "refuse a plan file whose SHA-256 differs")
	fs.StringVar(&o.out, "out", "", "output directory, created; must not exist")
	fs.StringVar(&o.metricsURL, "metrics-url", "", "save this URL's body at every measured stage boundary")
	fs.StringVar(&o.procStat, "proc-stat", "/proc/stat", "save this file's per-CPU lines at every measured stage boundary; empty for none")
	fs.DurationVar(&o.timeout, "timeout", 60*time.Second, "per-request deadline; reaching it is an error")
	fs.DurationVar(&o.sampleInterval, "sample-interval", 100*time.Millisecond, "in-flight sampling interval")
	if err := fs.Parse(args); err != nil {
		return nil, err
	}
	if fs.NArg() != 0 {
		return nil, fmt.Errorf("unexpected arguments: %v", fs.Args())
	}
	if o.endpoint == "" || o.bucket == "" || o.planPath == "" || o.out == "" {
		return nil, errors.New("-endpoint, -bucket, -plan and -out are required")
	}
	if o.timeout <= 0 || o.sampleInterval <= 0 {
		return nil, errors.New("-timeout and -sample-interval must be positive")
	}
	return o, nil
}

// record is one request, as the client saw it. Times are nanoseconds on the
// probe's monotonic clock from its start.
type record struct {
	Phase       string `json:"phase"`
	Load        string `json:"load"`
	Stage       string `json:"stage"`
	Shape       string `json:"shape"`
	PlanID      string `json:"plan_id"`
	Worker      int    `json:"worker"`
	SendNs      int64  `json:"send_ns"`
	ConnectedNs int64  `json:"connected_ns,omitempty"`
	WroteNs     int64  `json:"wrote_ns,omitempty"`
	FirstByteNs int64  `json:"first_byte_ns,omitempty"`
	LastByteNs  int64  `json:"last_byte_ns"`
	// NewConnection is true when this request had to open its worker's
	// connection: the first of a warm-up, or a reopening after a failure or a
	// server close, which the stage counts.
	NewConnection bool `json:"new_connection"`
	// FailedDial is true when this request's connection attempt failed; such
	// a request opened nothing and is a transport error.
	FailedDial  bool   `json:"failed_dial,omitempty"`
	Status      int    `json:"status,omitempty"`
	Entries     int    `json:"entries"`
	First       string `json:"first"`
	Last        string `json:"last"`
	Truncated   bool   `json:"truncated"`
	Match       bool   `json:"match"`
	Error       string `json:"error,omitempty"`
	ErrorKind   string `json:"error_kind,omitempty"`
	Mismatch    string `json:"mismatch,omitempty"`
	ServerError string `json:"server_error,omitempty"`
}

// conn is one worker's connection. The probe speaks HTTP/1.1 itself, rather
// than through net/http's Transport, because the Transport re-sends a GET on
// its own when a reused connection dies before answering, and that cannot be
// switched off.
type conn struct {
	c  net.Conn
	br *bufio.Reader
}

type prober struct {
	o        *options
	plan     *plan
	host     string
	path     string
	start    time.Time
	dialer   net.Dialer
	inFlight atomic.Int64
	conns    []*conn

	mu       sync.Mutex
	requests *bufio.Writer
	writeErr error
}

func (p *prober) now() int64 { return int64(time.Since(p.start)) }

func (p *prober) emit(r *record) {
	line, err := json.Marshal(r)
	p.mu.Lock()
	defer p.mu.Unlock()
	if err == nil {
		_, err = p.requests.Write(append(line, '\n'))
	}
	if err != nil && p.writeErr == nil {
		p.writeErr = err
	}
}

func (p *prober) closeConn(worker int) {
	if c := p.conns[worker]; c != nil {
		_ = c.c.Close()
		p.conns[worker] = nil
	}
}

// closeAll closes every worker's connection at the end of a stage and
// returns how many held bytes no request asked for.
func (p *prober) closeAll() int {
	found := 0
	for w, c := range p.conns {
		if c != nil && unsolicited(c) {
			found++
		}
		p.closeConn(w)
	}
	return found
}

// do sends one planned request on the worker's connection and reads its
// answer to the last byte before parsing it, so parse time is never inside
// the latency. The request's one absolute deadline governs dialing, writing
// and reading. Any failure closes the connection and is recorded; nothing is
// re-sent.
func (p *prober) do(worker int, req planRequest) *record {
	r := &record{Shape: req.Shape, PlanID: req.ID, Worker: worker}
	fail := func(kind string, err error) *record {
		r.LastByteNs = p.now()
		if timeoutKind := errorKind(err, kind); timeoutKind == "timeout" {
			kind = timeoutKind
		}
		r.ErrorKind, r.Error = kind, err.Error()
		p.closeConn(worker)
		return r
	}
	p.inFlight.Add(1)
	defer p.inFlight.Add(-1)
	r.SendNs = p.now()
	deadline := time.Now().Add(p.o.timeout)
	c := p.conns[worker]
	if c != nil && unsolicited(c) {
		return fail("protocol", errors.New("bytes arrived on the idle connection before this request"))
	}
	if c == nil {
		dialer := p.dialer
		dialer.Deadline = deadline
		nc, err := dialer.Dial("tcp", p.host)
		if err != nil {
			// A dial that failed opened nothing: it is a transport error,
			// counted apart from connections.
			r.FailedDial = true
			return fail(errorKind(err, "connect"), err)
		}
		r.NewConnection, r.ConnectedNs = true, p.now()
		c = &conn{c: nc, br: bufio.NewReaderSize(nc, 64*1024)}
		p.conns[worker] = c
	}
	if err := c.c.SetDeadline(deadline); err != nil {
		return fail("connect", err)
	}
	request := "GET " + p.path + "?" + req.query() + " HTTP/1.1\r\nHost: " + p.host +
		"\r\nUser-Agent: s3-listing-study-replay-probe\r\nAccept-Encoding: identity\r\n\r\n"
	if _, err := io.WriteString(c.c, request); err != nil {
		return fail(errorKind(err, "write"), err)
	}
	r.WroteNs = p.now()
	if _, err := c.br.Peek(1); err != nil {
		return fail(errorKind(err, "reset"), err)
	}
	r.FirstByteNs = p.now()
	if err := checkFraming(c.br); err != nil {
		return fail("protocol", err)
	}
	resp, err := http.ReadResponse(c.br, nil)
	if err != nil {
		return fail("protocol", err)
	}
	body, err := io.ReadAll(resp.Body)
	_ = resp.Body.Close()
	r.Status = resp.StatusCode
	r.ServerError = resp.Header.Get("x-swath-replay-error")
	if err != nil {
		return fail("short_read", err)
	}
	r.LastByteNs = p.now()
	if extra := c.br.Buffered(); extra > 0 {
		// Bytes past the declared body belong to no request; left in the
		// buffer they would be read as the next answer.
		return fail("protocol", fmt.Errorf("%d bytes after the declared body", extra))
	}
	if resp.Close {
		p.closeConn(worker)
	}
	if resp.StatusCode != http.StatusOK {
		r.ErrorKind, r.Error = "status", fmt.Sprintf("HTTP %d", resp.StatusCode)
		return r
	}
	got, err := parseListing(body)
	if err != nil {
		r.ErrorKind, r.Error = "unparseable", err.Error()
		return r
	}
	r.Entries, r.First, r.Last, r.Truncated = got.Count, got.First, got.Last, got.Truncated
	r.Mismatch = mismatch(req.Expect, got)
	r.Match = r.Mismatch == ""
	return r
}

// checkFraming reads the response's header block as sent, before net/http
// normalises it, and refuses any framing but the frozen server's: exactly one
// Content-Length and no Transfer-Encoding (route.go write sets the length on
// every answer).
func checkFraming(br *bufio.Reader) error {
	var head []byte
	for {
		// Only what has arrived: peeking further would wait for bytes a
		// short answer never sends. The block ends at the first empty line,
		// however it is terminated; a bare LF anywhere in it is refused below.
		peeked, _ := br.Peek(br.Buffered())
		if end := headerEnd(peeked); end >= 0 {
			head = peeked[:end]
			break
		}
		if br.Buffered() == br.Size() {
			return fmt.Errorf("no complete header block within %d bytes", br.Size())
		}
		if _, err := br.Peek(br.Buffered() + 1); err != nil {
			return fmt.Errorf("the header block ended early: %w", err)
		}
	}
	for i, c := range head {
		if (c == '\n' && (i == 0 || head[i-1] != '\r')) || (c == '\r' && (i+1 == len(head) || head[i+1] != '\n')) {
			return errors.New("a bare CR or LF in the header block")
		}
	}
	if !bytes.HasSuffix(head, []byte("\r\n\r\n")) {
		return errors.New("a header block not ended by CRLF CRLF")
	}
	lengths := 0
	for _, line := range bytes.Split(bytes.TrimSuffix(head, []byte("\r\n\r\n")), []byte("\r\n"))[1:] {
		if len(line) > 0 && (line[0] == ' ' || line[0] == '\t') {
			return errors.New("a folded header line")
		}
		name, _, _ := bytes.Cut(line, []byte(":"))
		switch strings.ToLower(string(bytes.TrimSpace(name))) {
		case "content-length":
			lengths++
		case "transfer-encoding":
			return errors.New("a Transfer-Encoding header")
		}
	}
	if lengths != 1 {
		return fmt.Errorf("%d Content-Length headers", lengths)
	}
	return nil
}

// headerEnd is the length of the header block through its terminating empty
// line, or -1 while none has arrived: the first LF followed by CRLF or LF.
func headerEnd(b []byte) int {
	for i := 0; i < len(b); i++ {
		if b[i] != '\n' {
			continue
		}
		if i+1 < len(b) && b[i+1] == '\n' {
			return i + 2
		}
		if i+2 < len(b) && b[i+1] == '\r' && b[i+2] == '\n' {
			return i + 3
		}
	}
	return -1
}

// unsolicited reports whether bytes have arrived on an idle connection that
// no request asked for: what is buffered, or what a non-blocking peek at the
// socket finds (MSG_PEEK|MSG_DONTWAIT, so nothing is consumed and nothing
// waits). It can only see bytes that have already arrived; a persistent
// connection cannot prove that none will.
func unsolicited(c *conn) bool {
	if c.br.Buffered() > 0 {
		return true
	}
	sc, ok := c.c.(syscall.Conn)
	if !ok {
		return false
	}
	raw, err := sc.SyscallConn()
	if err != nil {
		return false
	}
	found := false
	_ = raw.Read(func(fd uintptr) bool {
		var b [1]byte
		n, _, err := syscall.Recvfrom(int(fd), b[:], syscall.MSG_PEEK|syscall.MSG_DONTWAIT)
		found = err == nil && n > 0
		return true
	})
	return found
}

func errorKind(err error, otherwise string) string {
	var netErr net.Error
	switch {
	case errors.Is(err, syscall.ECONNREFUSED):
		return "refused"
	case errors.As(err, &netErr) && netErr.Timeout():
		return "timeout"
	case errors.Is(err, syscall.ECONNRESET), errors.Is(err, io.EOF), errors.Is(err, io.ErrUnexpectedEOF):
		return "reset"
	}
	return otherwise
}

// sequence hands out a phase's requests in a fixed order: a shape pattern
// built from the mix's weights, each shape cycling through its plan entries.
type sequence struct {
	pattern []string
	pools   map[string][]planRequest
	next    map[string]*atomic.Int64
	turn    atomic.Int64
}

func newSequence(pl *plan, mix map[string]int) *sequence {
	s := &sequence{pools: pl.Requests, next: map[string]*atomic.Int64{}}
	for _, shape := range shapeNames {
		for i := 0; i < mix[shape]; i++ {
			s.pattern = append(s.pattern, shape)
		}
		s.next[shape] = &atomic.Int64{}
	}
	return s
}

func (s *sequence) take() planRequest {
	shape := s.pattern[(s.turn.Add(1)-1)%int64(len(s.pattern))]
	pool := s.pools[shape]
	return pool[(s.next[shape].Add(1)-1)%int64(len(pool))]
}

// scrape is the server's metrics body at one boundary, kept raw: the probe
// does not interpret the server's meters.
type scrape struct {
	StartNs int64           `json:"start_ns"`
	EndNs   int64           `json:"end_ns"`
	Body    json.RawMessage `json:"body,omitempty"`
	Error   string          `json:"error,omitempty"`
}

func (p *prober) scrape() *scrape {
	if p.o.metricsURL == "" {
		return nil
	}
	s := &scrape{StartNs: p.now()}
	client := &http.Client{Timeout: 5 * time.Second, Transport: &http.Transport{Proxy: nil, DisableKeepAlives: true}}
	resp, err := client.Get(p.o.metricsURL)
	if err == nil {
		var body []byte
		body, err = io.ReadAll(resp.Body)
		_ = resp.Body.Close()
		switch {
		case err != nil:
		case resp.StatusCode != http.StatusOK:
			err = fmt.Errorf("HTTP %d", resp.StatusCode)
		case !json.Valid(body):
			err = errors.New("metrics body is not JSON")
		default:
			s.Body = body
		}
	}
	s.EndNs = p.now()
	if err != nil {
		s.Error = err.Error()
	}
	return s
}

// boundary is what the probe reads at a measured stage's start or end, with
// nothing in flight: the server's metrics, the host's per-CPU counters and
// its own CPU time, each timestamped. At the start the scrape comes first and
// the CPU reading last, immediately before load; at the end the CPU reading
// comes first, immediately after the drain, and the scrape last. So a slow
// scrape never sits inside the window the CPU shares are computed over.
type boundary struct {
	CPUAtNs    int64    `json:"cpu_at_ns"`
	CPUSeconds *float64 `json:"cpu_seconds"`
	CPUError   string   `json:"cpu_error,omitempty"`
	ProcStatNs int64    `json:"proc_stat_at_ns,omitempty"`
	ProcStat   []string `json:"proc_stat,omitempty"`
	Server     *scrape  `json:"server,omitempty"`
}

func (p *prober) boundary(opening bool) *boundary {
	b := &boundary{}
	if opening {
		b.Server = p.scrape()
		p.readProcStat(b)
		p.readCPU(b)
	} else {
		p.readCPU(b)
		p.readProcStat(b)
		b.Server = p.scrape()
	}
	return b
}

func (p *prober) readCPU(b *boundary) {
	var u syscall.Rusage
	err := syscall.Getrusage(syscall.RUSAGE_SELF, &u)
	b.CPUAtNs = p.now()
	if err != nil {
		b.CPUError = err.Error()
		return
	}
	seconds := float64(u.Utime.Nano()+u.Stime.Nano()) / 1e9
	b.CPUSeconds = &seconds
}

func (p *prober) readProcStat(b *boundary) {
	if p.o.procStat == "" {
		return
	}
	raw, err := os.ReadFile(p.o.procStat)
	b.ProcStatNs = p.now()
	if err != nil {
		return
	}
	for _, line := range strings.Split(string(raw), "\n") {
		if strings.HasPrefix(line, "cpu") && !strings.HasPrefix(line, "cpu ") {
			b.ProcStat = append(b.ProcStat, line)
		}
	}
}

type latency struct {
	Min    float64 `json:"min"`
	Median float64 `json:"median"`
	P90    float64 `json:"p90"`
	P99    float64 `json:"p99"`
	Max    float64 `json:"max"`
	Mean   float64 `json:"mean"`
}

type shapeStats struct {
	Count          int            `json:"count"`
	Errors         int            `json:"errors"`
	ErrorKinds     map[string]int `json:"error_kinds"`
	Mismatches     int            `json:"mismatches"`
	NewConnections int            `json:"new_connections"`
	// Send to last byte, and send to first byte, of every measured request,
	// errors included: an error's time is part of what a client saw.
	LatencyMs   *latency `json:"latency_ms"`
	FirstByteMs *latency `json:"first_byte_ms"`
}

type stageSummary struct {
	Phase        string                 `json:"phase"`
	Load         string                 `json:"load"`
	Concurrency  int                    `json:"concurrency"`
	Warmup       *shapeStats            `json:"warmup"`
	StartNs      int64                  `json:"start_ns"`
	StopNs       int64                  `json:"stop_ns"`
	DrainedNs    int64                  `json:"drained_ns"`
	AfterStop    int                    `json:"sent_after_stop"`
	AchievedMean float64                `json:"achieved_mean_concurrency"`
	Shapes       map[string]*shapeStats `json:"shapes"`
	All          *shapeStats            `json:"all"`
	// Run is every request of the measured run, those sent after the window
	// included: what the server's meters between the boundaries saw. Sent is
	// its count per shape.
	Run  *shapeStats    `json:"run"`
	Sent map[string]int `json:"sent"`
	// UnsolicitedAtClose is how many connections held bytes no request asked
	// for when the stage closed them.
	UnsolicitedAtClose int `json:"unsolicited_at_close"`
	// Per worker across the stage: a worker's first connection is expected;
	// any later one is a reopening. A worker that sent nothing in the warm-up,
	// or nothing in the measured run, is counted apart: that is a concurrency
	// shortfall, not a connection failure.
	ReopenedConnections  int       `json:"reopened_connections"`
	FailedDials          int       `json:"failed_dials"`
	WorkersWithoutWarmup int       `json:"workers_without_warmup"`
	WorkersNotMeasured   int       `json:"workers_not_measured"`
	AtStart              *boundary `json:"at_start"`
	AtEnd                *boundary `json:"at_end"`
}

// nearestRank is the p-th percentile of sorted values by nearest rank.
func nearestRank(sorted []float64, p float64) float64 {
	if len(sorted) == 0 {
		return 0
	}
	rank := int(math.Ceil(p / 100 * float64(len(sorted))))
	return sorted[min(max(rank, 1), len(sorted))-1]
}

func summarise(values []float64) *latency {
	if len(values) == 0 {
		return nil
	}
	sort.Float64s(values)
	sum := 0.0
	for _, v := range values {
		sum += v
	}
	return &latency{
		Min: values[0], Median: nearestRank(values, 50), P90: nearestRank(values, 90),
		P99: nearestRank(values, 99), Max: values[len(values)-1], Mean: sum / float64(len(values)),
	}
}

// meanConcurrency is the exact time-average of requests in flight over
// [from, to): every request contributes the part of its send-to-last-byte
// interval inside the window, whichever stage it was counted in.
func meanConcurrency(records []*record, from, to int64) float64 {
	if to <= from {
		return 0
	}
	var busy int64
	for _, r := range records {
		lo, hi := max(r.SendNs, from), min(r.LastByteNs, to)
		if hi > lo {
			busy += hi - lo
		}
	}
	return float64(busy) / float64(to-from)
}

func stats(records []*record) *shapeStats {
	s := &shapeStats{ErrorKinds: map[string]int{}}
	var total, first []float64
	for _, r := range records {
		s.Count++
		if r.Error != "" {
			s.Errors++
			s.ErrorKinds[r.ErrorKind]++
		} else if !r.Match {
			s.Mismatches++
		}
		if r.NewConnection {
			s.NewConnections++
		}
		total = append(total, float64(r.LastByteNs-r.SendNs)/1e6)
		if r.FirstByteNs > 0 {
			first = append(first, float64(r.FirstByteNs-r.SendNs)/1e6)
		}
	}
	s.LatencyMs, s.FirstByteMs = summarise(total), summarise(first)
	return s
}

// drive runs workers closed-loop until stop, each starting at its own offset
// within the stagger, and waits for every request already sent. It returns
// every record, labelled by the stage it was sent in.
func (p *prober) drive(phase, load, stage string, workers int, stagger time.Duration, stop int64, seq *sequence) []*record {
	begin := p.now()
	var mu sync.Mutex
	var out []*record
	var wg sync.WaitGroup
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func(worker int) {
			defer wg.Done()
			// The plan keeps the stagger inside every window; the sleep is
			// bounded by the stop all the same.
			if offset := min(begin+int64(stagger)*int64(worker)/int64(workers), stop); offset > p.now() {
				time.Sleep(time.Duration(offset - p.now()))
			}
			for p.now() < stop {
				r := p.do(worker, seq.take())
				r.Phase, r.Load, r.Stage = phase, load, stage
				if r.SendNs >= stop {
					r.Stage = "after_stop"
				}
				p.emit(r)
				mu.Lock()
				out = append(out, r)
				mu.Unlock()
			}
		}(w)
	}
	wg.Wait()
	return out
}

// runStage is one phase at one load: a warm-up that opens the workers'
// connections and is drained, the start boundary, the measured stage, its
// drain, the end boundary. No request is in flight at either boundary, so
// the server's meters between them hold this stage's requests and no others.
func (p *prober) runStage(phase phaseDesign, load string, seq *sequence) *stageSummary {
	d := p.plan.Header.Design
	workers := d.concurrency(load)
	stagger := time.Duration(d.StartStaggerMs * float64(time.Millisecond))
	sum := &stageSummary{Phase: phase.Name, Load: load, Concurrency: workers}
	warm := p.drive(phase.Name, load, "warmup", workers, stagger, p.now()+int64(d.WarmupS*1e9), seq)
	sum.Warmup = stats(warm)
	sum.AtStart = p.boundary(true)
	sum.StartNs = p.now()
	sum.StopNs = sum.StartNs + int64(d.DurationS[phase.Name][load]*1e9)
	measured := p.drive(phase.Name, load, "measured", workers, stagger, sum.StopNs, seq)
	sum.DrainedNs = p.now()
	sum.AtEnd = p.boundary(false)
	sum.UnsolicitedAtClose = p.closeAll()
	sum.AchievedMean = meanConcurrency(measured, sum.StartNs, sum.StopNs)
	sum.ReopenedConnections, sum.FailedDials, sum.WorkersWithoutWarmup, sum.WorkersNotMeasured = connectionAccount(workers, warm, measured)
	var kept []*record
	byShape := map[string][]*record{}
	sum.Run, sum.Sent = stats(measured), map[string]int{}
	for _, r := range measured {
		sum.Sent[r.Shape]++
	}
	for _, r := range measured {
		if r.Stage != "measured" {
			sum.AfterStop++
			continue
		}
		kept = append(kept, r)
		byShape[r.Shape] = append(byShape[r.Shape], r)
	}
	sum.Shapes = map[string]*shapeStats{}
	for shape, rs := range byShape {
		sum.Shapes[shape] = stats(rs)
	}
	sum.All = stats(kept)
	return sum
}

// connectionAccount counts, per worker, the connections it opened after its
// first, the dials that failed (which opened nothing), and the workers that
// sent nothing in the warm-up or in the measured run.
func connectionAccount(workers int, warm, measured []*record) (reopened, failedDials, withoutWarmup, notMeasured int) {
	opened := make([]int, workers)
	warmed := make([]bool, workers)
	ran := make([]bool, workers)
	for _, r := range warm {
		warmed[r.Worker] = true
		if r.NewConnection {
			opened[r.Worker]++
		}
		if r.FailedDial {
			failedDials++
		}
	}
	for _, r := range measured {
		ran[r.Worker] = true
		if r.NewConnection {
			opened[r.Worker]++
		}
		if r.FailedDial {
			failedDials++
		}
	}
	for w := 0; w < workers; w++ {
		reopened += max(0, opened[w]-1)
		if !warmed[w] {
			withoutWarmup++
		}
		if !ran[w] {
			notMeasured++
		}
	}
	return reopened, failedDials, withoutWarmup, notMeasured
}

type inflightSample struct {
	AtNs     int64  `json:"at_ns"`
	Stage    string `json:"stage"`
	InFlight int64  `json:"in_flight"`
}

func run(o *options) error {
	raw, err := os.ReadFile(o.planPath)
	if err != nil {
		return usageError{err}
	}
	pl, err := parsePlan(raw)
	if err != nil {
		return usageError{err}
	}
	if o.planSHA256 != "" && pl.FileSHA256 != o.planSHA256 {
		return usageError{fmt.Errorf("plan file digests %s, not %s", pl.FileSHA256, o.planSHA256)}
	}
	endpoint, err := url.Parse(o.endpoint)
	if err != nil || endpoint.Scheme != "http" || endpoint.Host == "" {
		return usageError{fmt.Errorf("-endpoint must be an http:// URL: %q", o.endpoint)}
	}
	if err := os.Mkdir(o.out, 0o755); err != nil {
		return err
	}
	requestsFile, err := os.Create(filepath.Join(o.out, "requests.jsonl"))
	if err != nil {
		return err
	}
	defer requestsFile.Close()
	p := &prober{
		o:        o,
		plan:     pl,
		host:     endpoint.Host,
		path:     strings.TrimRight(endpoint.Path, "/") + "/" + o.bucket,
		dialer:   net.Dialer{Timeout: 10 * time.Second, KeepAlive: 30 * time.Second},
		conns:    make([]*conn, pl.Header.Design.TargetConcurrency),
		start:    time.Now(),
		requests: bufio.NewWriterSize(requestsFile, 1<<20),
	}
	startedAt := p.start.UTC()

	var samples []inflightSample
	var stageNow atomic.Value
	stageNow.Store("")
	samplerStop := make(chan struct{})
	samplerDone := make(chan struct{})
	go func() {
		defer close(samplerDone)
		ticker := time.NewTicker(o.sampleInterval)
		defer ticker.Stop()
		for {
			select {
			case <-samplerStop:
				return
			case <-ticker.C:
				samples = append(samples, inflightSample{p.now(), stageNow.Load().(string), p.inFlight.Load()})
			}
		}
	}()

	var stages []*stageSummary
	for _, phase := range pl.Header.Design.Phases {
		seq := newSequence(pl, phase.Mix)
		for _, load := range pl.Header.Design.Loads {
			stageNow.Store(phase.Name + "/" + load)
			stages = append(stages, p.runStage(phase, load, seq))
		}
	}
	close(samplerStop)
	<-samplerDone
	finished := p.now()

	if err := p.requests.Flush(); err != nil {
		return err
	}
	if p.writeErr != nil {
		return p.writeErr
	}
	if err := requestsFile.Close(); err != nil {
		return err
	}
	if err := writeJSONLines(filepath.Join(o.out, "inflight.jsonl"), samples); err != nil {
		return err
	}
	summary := map[string]any{
		"schema":     summarySchema,
		"started_at": startedAt.Format(time.RFC3339Nano),
		"elapsed_ns": finished,
		"options": map[string]any{
			"endpoint": o.endpoint, "bucket": o.bucket, "metrics_url": o.metricsURL, "proc_stat": o.procStat,
			"timeout_s": o.timeout.Seconds(), "sample_interval_s": o.sampleInterval.Seconds(),
		},
		"plan": map[string]any{"file_sha256": pl.FileSHA256, "header": pl.Header},
		"runtime": map[string]any{
			"go_version": runtime.Version(), "gomaxprocs": runtime.GOMAXPROCS(0), "num_cpu": runtime.NumCPU(),
			"env": map[string]string{"GOMAXPROCS": os.Getenv("GOMAXPROCS"), "GOGC": os.Getenv("GOGC"),
				"GOMEMLIMIT": os.Getenv("GOMEMLIMIT"), "GODEBUG": os.Getenv("GODEBUG")},
		},
		"stages": stages,
	}
	return writeJSON(filepath.Join(o.out, "summary.json"), summary)
}

func writeJSONLines[T any](path string, rows []T) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	w := bufio.NewWriter(f)
	encoder := json.NewEncoder(w)
	for _, row := range rows {
		if err := encoder.Encode(row); err != nil {
			f.Close()
			return err
		}
	}
	if err := w.Flush(); err != nil {
		f.Close()
		return err
	}
	return f.Close()
}

// writeJSON writes v through a temporary file and a rename, so the path holds
// either the whole document or nothing.
func writeJSON(path string, v any) error {
	body, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	pending := path + ".pending"
	if err := os.WriteFile(pending, append(body, '\n'), 0o644); err != nil {
		_ = os.Remove(pending)
		return err
	}
	return os.Rename(pending, path)
}

type usageError struct{ error }

func main() {
	o, err := parseOptions(os.Args[1:])
	if err != nil {
		if !errors.Is(err, flag.ErrHelp) {
			fmt.Fprintln(os.Stderr, "replay-probe:", err)
		}
		os.Exit(2)
	}
	if err := run(o); err != nil {
		fmt.Fprintln(os.Stderr, "replay-probe:", err)
		var usage usageError
		if errors.As(err, &usage) {
			os.Exit(2)
		}
		os.Exit(1)
	}
}
