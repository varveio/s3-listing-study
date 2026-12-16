// Command replay-probe is the study's client-side known-answer check for the
// replay instrument.
//
// It sends ListObjectsV2 requests of each shape the replay server prices
// (worker pages, pivot probes, structure probes, and a mixture) from a plan
// whose every answer is known in advance, first one at a time and then at a
// target concurrency after a warm-up, and records one line per request: when
// it was sent, when its first and last byte arrived (monotonic clock), the
// HTTP status, what the answer held, and whether that matched the plan. It
// never retries: a 5xx, a refused connection, a short read or a wrong answer
// is a line saying so. It also samples requests in flight, reads its own CPU
// time at every stage boundary, and can save the server's raw metrics
// document at the same boundaries so the server's meters and the client's
// clock cover the same intervals.
//
// The study owns this program because Varve builds the server it measures;
// it shares no code with the server or with Swath.
//
// Usage:
//
//	replay-probe -endpoint URL -bucket NAME -plan FILE -out DIR
//	  [-plan-sha256 HEX] [-phases worker_page,pivot_probe,structure_probe,mixed]
//	  [-concurrency N] [-serial 10s] [-warmup 5s] [-duration 30s]
//	  [-mix worker_page=8,pivot_probe=1,structure_probe=1]
//	  [-metrics-url URL] [-timeout 60s] [-sample-interval 100ms]
//
// It writes requests.jsonl, inflight.jsonl and summary.json into -out, which
// must not exist yet. Exit 0 means every phase ran; errors and mismatches are
// data in the output, not a failed run. Exit 2 is a bad command line or plan,
// exit 1 a failure to write the output.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptrace"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"syscall"
	"time"
)

const summarySchema = "s3-listing-study/replay-probe-summary/1"

type options struct {
	endpoint       string
	bucket         string
	planPath       string
	planSHA256     string
	out            string
	phases         []string
	concurrency    int
	serial         time.Duration
	warmup         time.Duration
	duration       time.Duration
	mix            map[string]int
	metricsURL     string
	timeout        time.Duration
	sampleInterval time.Duration
}

func parseOptions(args []string) (*options, error) {
	fs := flag.NewFlagSet("replay-probe", flag.ContinueOnError)
	o := &options{}
	var phases, mix string
	fs.StringVar(&o.endpoint, "endpoint", "", "replay endpoint, e.g. http://127.0.0.1:19090")
	fs.StringVar(&o.bucket, "bucket", "", "bucket the server answers for")
	fs.StringVar(&o.planPath, "plan", "", "plan file (JSON lines)")
	fs.StringVar(&o.planSHA256, "plan-sha256", "", "refuse a plan file whose SHA-256 differs")
	fs.StringVar(&o.out, "out", "", "output directory, created; must not exist")
	fs.StringVar(&phases, "phases", "worker_page,pivot_probe,structure_probe,mixed", "phases, in order")
	fs.IntVar(&o.concurrency, "concurrency", 64, "requests in flight in each concurrent stage")
	fs.DurationVar(&o.serial, "serial", 10*time.Second, "serial stage length per phase")
	fs.DurationVar(&o.warmup, "warmup", 5*time.Second, "warm-up before each concurrent stage, recorded and excluded")
	fs.DurationVar(&o.duration, "duration", 30*time.Second, "measured concurrent stage length per phase")
	fs.StringVar(&mix, "mix", "worker_page=8,pivot_probe=1,structure_probe=1", "shape weights of the mixed phase")
	fs.StringVar(&o.metricsURL, "metrics-url", "", "save this URL's body at every stage boundary")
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
	if o.concurrency < 1 || o.serial < 0 || o.warmup < 0 || o.duration <= 0 || o.timeout <= 0 || o.sampleInterval <= 0 {
		return nil, errors.New("-concurrency, -duration, -timeout and -sample-interval must be positive; -serial and -warmup not negative")
	}
	known := map[string]bool{"mixed": true}
	for _, s := range shapeNames {
		known[s] = true
	}
	for _, p := range strings.Split(phases, ",") {
		if !known[p] {
			return nil, fmt.Errorf("unknown phase %q", p)
		}
		o.phases = append(o.phases, p)
	}
	o.mix = map[string]int{}
	for _, pair := range strings.Split(mix, ",") {
		name, value, ok := strings.Cut(pair, "=")
		weight, err := strconv.Atoi(value)
		if !ok || err != nil || weight < 0 || !known[name] || name == "mixed" {
			return nil, fmt.Errorf("bad -mix entry %q", pair)
		}
		o.mix[name] = weight
	}
	return o, nil
}

// record is one request, as the client saw it. Times are nanoseconds on the
// probe's monotonic clock from its start.
type record struct {
	Phase       string `json:"phase"`
	Stage       string `json:"stage"`
	Shape       string `json:"shape"`
	PlanID      string `json:"plan_id"`
	Worker      int    `json:"worker"`
	SendNs      int64  `json:"send_ns"`
	FirstByteNs int64  `json:"first_byte_ns,omitempty"`
	LastByteNs  int64  `json:"last_byte_ns"`
	Status      int    `json:"status,omitempty"`
	// Connections the transport obtained for this request. More than one means
	// net/http re-sent it on a fresh connection, which it does for a GET on a
	// reused connection that died before answering; counted, never hidden.
	Connections int    `json:"connections"`
	Reused      bool   `json:"reused"`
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

type prober struct {
	o        *options
	plan     *plan
	client   *http.Client
	start    time.Time
	inFlight atomic.Int64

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

// do sends one planned request and reads its answer to the last byte before
// parsing it, so parse time is never inside the latency.
func (p *prober) do(req planRequest) *record {
	r := &record{Shape: req.Shape, PlanID: req.ID}
	u := strings.TrimRight(p.o.endpoint, "/") + "/" + p.o.bucket + "?" + req.query()
	var firstByte atomic.Int64
	trace := &httptrace.ClientTrace{
		GotConn: func(info httptrace.GotConnInfo) {
			r.Connections++
			r.Reused = info.Reused
		},
		GotFirstResponseByte: func() { firstByte.Store(p.now()) },
	}
	httpReq, err := http.NewRequestWithContext(httptrace.WithClientTrace(context.Background(), trace), http.MethodGet, u, nil)
	if err != nil {
		r.SendNs, r.LastByteNs = p.now(), p.now()
		r.ErrorKind, r.Error = "request", err.Error()
		return r
	}
	p.inFlight.Add(1)
	r.SendNs = p.now()
	resp, err := p.client.Do(httpReq)
	if err != nil {
		r.LastByteNs = p.now()
		p.inFlight.Add(-1)
		r.FirstByteNs = firstByte.Load()
		r.ErrorKind, r.Error = transportKind(err), err.Error()
		return r
	}
	body, readErr := io.ReadAll(resp.Body)
	r.LastByteNs = p.now()
	p.inFlight.Add(-1)
	_ = resp.Body.Close()
	r.FirstByteNs = firstByte.Load()
	r.Status = resp.StatusCode
	r.ServerError = resp.Header.Get("x-swath-replay-error")
	switch {
	case readErr != nil:
		r.ErrorKind, r.Error = "short_read", readErr.Error()
		if transportKind(readErr) == "timeout" {
			r.ErrorKind = "timeout"
		}
	case resp.StatusCode != http.StatusOK:
		r.ErrorKind, r.Error = "status", fmt.Sprintf("HTTP %d", resp.StatusCode)
	}
	if r.Error != "" {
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

func transportKind(err error) string {
	var netErr net.Error
	switch {
	case errors.Is(err, syscall.ECONNREFUSED):
		return "refused"
	case errors.Is(err, syscall.ECONNRESET), errors.Is(err, io.EOF), errors.Is(err, io.ErrUnexpectedEOF):
		return "reset"
	case errors.As(err, &netErr) && netErr.Timeout():
		return "timeout"
	}
	return "transport"
}

// sequence hands out a phase's requests in a fixed order: a single-shape
// phase cycles through that shape's plan entries, a mixed phase cycles
// through a shape pattern built from the weights.
type sequence struct {
	pattern []string
	pools   map[string][]planRequest
	next    map[string]*atomic.Int64
	turn    atomic.Int64
}

func newSequence(pl *plan, phase string, mix map[string]int) (*sequence, error) {
	s := &sequence{pools: pl.Requests, next: map[string]*atomic.Int64{}}
	if phase != "mixed" {
		s.pattern = []string{phase}
	} else {
		for _, shape := range shapeNames {
			for i := 0; i < mix[shape]; i++ {
				s.pattern = append(s.pattern, shape)
			}
		}
	}
	if len(s.pattern) == 0 {
		return nil, errors.New("the mixed phase has no weight on any shape")
	}
	for _, shape := range s.pattern {
		if len(pl.Requests[shape]) == 0 {
			return nil, fmt.Errorf("phase %s needs %s requests and the plan has none", phase, shape)
		}
		s.next[shape] = &atomic.Int64{}
	}
	return s, nil
}

func (s *sequence) take() planRequest {
	shape := s.pattern[(s.turn.Add(1)-1)%int64(len(s.pattern))]
	pool := s.pools[shape]
	return pool[(s.next[shape].Add(1)-1)%int64(len(pool))]
}

// scrape is the server's metrics body at one stage boundary, kept raw: the
// probe does not interpret the server's meters.
type scrape struct {
	AtNs  int64           `json:"at_ns"`
	Body  json.RawMessage `json:"body,omitempty"`
	Error string          `json:"error,omitempty"`
}

func (p *prober) scrape() *scrape {
	if p.o.metricsURL == "" {
		return nil
	}
	s := &scrape{AtNs: p.now()}
	client := &http.Client{Timeout: 5 * time.Second}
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
	if err != nil {
		s.Error = err.Error()
	}
	return s
}

func cpuSeconds() float64 {
	var u syscall.Rusage
	if err := syscall.Getrusage(syscall.RUSAGE_SELF, &u); err != nil {
		return -1
	}
	return float64(u.Utime.Nano()+u.Stime.Nano()) / 1e9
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
	Count            int            `json:"count"`
	Errors           int            `json:"errors"`
	ErrorKinds       map[string]int `json:"error_kinds"`
	Mismatches       int            `json:"mismatches"`
	TransportResends int            `json:"transport_resends"`
	// Send to last byte, and send to first byte, of every request in the
	// stage, errors included: an error's time is part of what a client saw.
	LatencyMs   *latency `json:"latency_ms"`
	FirstByteMs *latency `json:"first_byte_ms"`
}

type stageSummary struct {
	Phase             string                 `json:"phase"`
	Stage             string                 `json:"stage"`
	TargetConcurrency int                    `json:"target_concurrency"`
	WarmupStartNs     int64                  `json:"warmup_start_ns,omitempty"`
	StartNs           int64                  `json:"start_ns"`
	StopNs            int64                  `json:"stop_ns"`
	DrainedNs         int64                  `json:"drained_ns"`
	CPUSeconds        float64                `json:"cpu_seconds"`
	AchievedMean      float64                `json:"achieved_mean_concurrency"`
	Shapes            map[string]*shapeStats `json:"shapes"`
	All               *shapeStats            `json:"all"`
	ServerAtStart     *scrape                `json:"server_at_start,omitempty"`
	ServerAtDrain     *scrape                `json:"server_at_drain,omitempty"`
}

// nearestRank is the p-th percentile of sorted values by nearest rank.
func nearestRank(sorted []float64, p float64) float64 {
	if len(sorted) == 0 {
		return 0
	}
	rank := int(p/100*float64(len(sorted)) + 0.999999999)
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
// [from, to): each request contributes the part of its send-to-last-byte
// interval inside the window.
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
		if r.Connections > 1 {
			s.TransportResends++
		}
		total = append(total, float64(r.LastByteNs-r.SendNs)/1e6)
		if r.FirstByteNs > 0 {
			first = append(first, float64(r.FirstByteNs-r.SendNs)/1e6)
		}
	}
	s.LatencyMs, s.FirstByteMs = summarise(total), summarise(first)
	return s
}

type inflightSample struct {
	AtNs     int64  `json:"at_ns"`
	Phase    string `json:"phase"`
	InFlight int64  `json:"in_flight"`
}

// runStage drives workers until stop, then waits for every request already
// sent. Requests sent before the warm-up ends are recorded as warm-up.
func (p *prober) runStage(phase, stage string, workers int, warmup, length time.Duration, seq *sequence) *stageSummary {
	sum := &stageSummary{Phase: phase, Stage: stage, TargetConcurrency: workers}
	var cpuAtStart float64
	var warmupDone chan struct{}
	if warmup == 0 {
		sum.ServerAtStart = p.scrape()
		cpuAtStart = cpuSeconds()
	}
	begin := p.now()
	measured := begin + int64(warmup)
	stop := measured + int64(length)
	if warmup > 0 {
		// The measured stage's server scrape and CPU reading are taken when
		// the warm-up ends, while the workers keep going.
		sum.WarmupStartNs = begin
		warmupDone = make(chan struct{})
		go func() {
			defer close(warmupDone)
			time.Sleep(time.Duration(measured - p.now()))
			sum.ServerAtStart = p.scrape()
			cpuAtStart = cpuSeconds()
		}()
	}
	sum.StartNs, sum.StopNs = measured, stop

	var mu sync.Mutex
	var kept []*record
	var wg sync.WaitGroup
	for w := 0; w < workers; w++ {
		wg.Add(1)
		go func(worker int) {
			defer wg.Done()
			for p.now() < stop {
				r := p.do(seq.take())
				r.Phase, r.Worker = phase, worker
				r.Stage = stage
				if r.SendNs < measured {
					r.Stage = "warmup"
				}
				p.emit(r)
				if r.Stage == stage {
					mu.Lock()
					kept = append(kept, r)
					mu.Unlock()
				}
			}
		}(w)
	}
	wg.Wait()
	sum.DrainedNs = p.now()
	if warmupDone != nil {
		<-warmupDone
	}
	cpuAtDrain := cpuSeconds()
	sum.ServerAtDrain = p.scrape()
	sum.AchievedMean = meanConcurrency(kept, measured, stop)
	byShape := map[string][]*record{}
	for _, r := range kept {
		byShape[r.Shape] = append(byShape[r.Shape], r)
	}
	sum.Shapes = map[string]*shapeStats{}
	for shape, rs := range byShape {
		sum.Shapes[shape] = stats(rs)
	}
	sum.All = stats(kept)
	sum.CPUSeconds = cpuAtDrain - cpuAtStart
	return sum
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
	sequences := map[string]*sequence{}
	for _, phase := range o.phases {
		if sequences[phase], err = newSequence(pl, phase, o.mix); err != nil {
			return usageError{err}
		}
	}
	if err := os.Mkdir(o.out, 0o755); err != nil {
		return err
	}
	requestsFile, err := os.Create(filepath.Join(o.out, "requests.jsonl"))
	if err != nil {
		return err
	}
	defer requestsFile.Close()
	transport := &http.Transport{
		Proxy:               nil,
		DialContext:         (&net.Dialer{Timeout: 10 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		MaxIdleConnsPerHost: o.concurrency + 1,
		IdleConnTimeout:     90 * time.Second,
		DisableCompression:  true,
	}
	p := &prober{
		o:    o,
		plan: pl,
		client: &http.Client{
			Transport:     transport,
			Timeout:       o.timeout,
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
		},
		start:    time.Now(),
		requests: bufio.NewWriterSize(requestsFile, 1<<20),
	}
	startedAt := p.start.UTC()

	var samples []inflightSample
	var phaseNow atomic.Value
	phaseNow.Store("")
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
				samples = append(samples, inflightSample{p.now(), phaseNow.Load().(string), p.inFlight.Load()})
			}
		}
	}()

	var stages []*stageSummary
	for _, phase := range o.phases {
		phaseNow.Store(phase)
		if o.serial > 0 {
			stages = append(stages, p.runStage(phase, "serial", 1, 0, o.serial, sequences[phase]))
		}
		stages = append(stages, p.runStage(phase, "concurrent", o.concurrency, o.warmup, o.duration, sequences[phase]))
		transport.CloseIdleConnections()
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
			"endpoint": o.endpoint, "bucket": o.bucket, "phases": o.phases,
			"concurrency": o.concurrency, "serial_s": o.serial.Seconds(), "warmup_s": o.warmup.Seconds(),
			"duration_s": o.duration.Seconds(), "mix": o.mix, "metrics_url": o.metricsURL,
			"timeout_s": o.timeout.Seconds(), "sample_interval_s": o.sampleInterval.Seconds(),
		},
		"plan": map[string]any{
			"file_sha256":    pl.FileSHA256,
			"body_sha256":    pl.Header.BodySHA256,
			"fixture_sha256": pl.Header.FixtureSHA256,
			"counts":         pl.Header.Counts,
		},
		"runtime": map[string]any{
			"go_version": runtime.Version(), "gomaxprocs": runtime.GOMAXPROCS(0), "num_cpu": runtime.NumCPU(),
			"cpu_seconds_total": cpuSeconds(),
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

func writeJSON(path string, v any) error {
	body, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	return os.WriteFile(path, append(body, '\n'), 0o644)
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
