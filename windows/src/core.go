package main

import (
	"bufio"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math/rand"
	"net"
	"net/http"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const ()

// Local ports. The usual ones first; Windows sometimes reserves them (Hyper-V / WSL "excluded port ranges") or
// another program uses them, then free ones are picked.
var (
	xraySocks = 10808
	xrayHTTP  = 10809
	relayPort = 10810 // what Windows' proxy setting points at (counts the traffic, then hands it to Xray)
	portMu    sync.Mutex
)

func canListen(port int) bool {
	l, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", port))
	if err != nil {
		return false
	}
	l.Close()
	return true
}

// pickPorts: the two ports Xray will listen on.
func pickPorts() (int, int) {
	portMu.Lock()
	defer portMu.Unlock()
	if !canListen(xraySocks) || !canListen(xrayHTTP) {
		for _, b := range []int{10808, 20808, 30808, 40808} {
			if canListen(b) && canListen(b+1) {
				xraySocks, xrayHTTP = b, b+1
				break
			}
			xraySocks, xrayHTTP = freePort(), freePort()
			for xrayHTTP == xraySocks {
				xrayHTTP = freePort()
			}
		}
		logf("local ports: socks %d, http %d", xraySocks, xrayHTTP)
	}
	return xraySocks, xrayHTTP
}

func httpPort() int {
	portMu.Lock()
	defer portMu.Unlock()
	return xrayHTTP
}

var testURL = envOr("NFVPN_TESTURL", "https://www.gstatic.com/generate_204")

func envOr(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}

var (
	stateMu  sync.Mutex
	state    = "disconnected"
	curName  string
	session  int64
	connMu   sync.Mutex
	cmdMu    sync.Mutex
	coreCmd  *proc
	rxBytes  int64
	txBytes  int64
	rx0, tx0 int64
)

func getState() string {
	stateMu.Lock()
	defer stateMu.Unlock()
	return state
}

func vpnOn() bool {
	s := getState()
	return strings.HasPrefix(s, "connected") || s == "noping" || s == "checking"
}

func setState(s string) {
	stateMu.Lock()
	if strings.HasPrefix(s, "connected") && !strings.HasPrefix(state, "connected") {
		rx0, tx0 = atomic.LoadInt64(&rxBytes), atomic.LoadInt64(&txBytes)
	}
	prev := state
	state = s
	stateMu.Unlock()
	logf("state: %s", s)
	js("window.__vpn && window.__vpn(" + q(s) + ")")
	on := func(x string) bool { return strings.HasPrefix(x, "connected") || x == "noping" }
	if on(s) != on(prev) || (s == "disconnected" && prev != s) {
		go publicIP()
	}
}

func traffic() string {
	if !strings.HasPrefix(getState(), "connected") {
		return "0,0"
	}
	if atomic.LoadInt32(&svcActive) == 1 {
		return fmt.Sprintf("%d,%d", atomic.LoadUint64(&svcRx), atomic.LoadUint64(&svcTx))
	}
	rx, tx := atomic.LoadInt64(&rxBytes)-rx0, atomic.LoadInt64(&txBytes)-tx0
	if rx < 0 {
		rx = 0
	}
	if tx < 0 {
		tx = 0
	}
	return fmt.Sprintf("%d,%d", rx, tx)
}

func xrayPath() string { return filepath.Join(coreDir, xrayExe) }

type proc struct {
	cmd  *exec.Cmd
	done chan struct{}
}

func (p *proc) alive() bool {
	if p == nil {
		return false
	}
	select {
	case <-p.done:
		return false
	default:
		return true
	}
}

func (p *proc) kill() {
	if p != nil && p.cmd.Process != nil {
		_ = p.cmd.Process.Kill()
	}
}

// startXray runs the core; the config goes in through stdin (never written to disk). Output goes to the log.
func startXray(cfg []byte, name string, logIt bool) (*proc, string, error) {
	return startXrayIn(cfg, name, "", logIt)
}

func startXrayIn(cfg []byte, name, _ string, logIt ...bool) (*proc, string, error) {
	if _, err := os.Stat(xrayPath()); err != nil {
		return nil, "", errors.New("core/" + xrayExe + " پیدا نشد")
	}
	cmd := exec.Command(xrayPath(), "run", "-c", "stdin:", "-format", "json")
	cmd.Dir = coreDir
	cmd.Env = coreEnv()
	cmd.Stdin = strings.NewReader(string(cfg))
	hideWindow(cmd)
	var pw *io.PipeWriter
	if len(logIt) == 0 || logIt[0] {
		var pr *io.PipeReader
		pr, pw = io.Pipe()
		cmd.Stdout, cmd.Stderr = pw, pw
		go func() {
			sc := bufio.NewScanner(pr)
			n := 0
			for sc.Scan() {
				if n++; n < 600 {
					logf("xray: %s", trim(sc.Text(), 220))
				}
			}
		}()
	}
	if err := cmd.Start(); err != nil {
		if pw != nil {
			pw.Close()
		}
		return nil, "", err
	}
	afterStart(cmd)
	p := &proc{cmd: cmd, done: make(chan struct{})}
	go func() {
		_ = cmd.Wait()
		if pw != nil {
			pw.Close()
		}
		close(p.done)
	}()
	return p, "", nil
}

// coreEnv: a minimal environment, so nothing outside our folder can feed the core extra config files.
func coreEnv() []string {
	env := []string{"XRAY_LOCATION_ASSET=" + coreDir}
	for _, k := range []string{"SystemRoot", "windir", "TEMP", "TMP", "PATH", "HOME"} {
		if v := os.Getenv(k); v != "" {
			env = append(env, k+"="+v)
		}
	}
	return env
}

func trim(s string, n int) string {
	if len(s) > n {
		return s[:n] + "…"
	}
	return s
}

func waitPort(port int, c *proc, d time.Duration) bool {
	end := time.Now().Add(d)
	for time.Now().Before(end) {
		if c != nil && !c.alive() {
			return false
		}
		if conn, err := net.DialTimeout("tcp", fmt.Sprintf("127.0.0.1:%d", port), 300*time.Millisecond); err == nil {
			conn.Close()
			return true
		}
		time.Sleep(120 * time.Millisecond)
	}
	return false
}

// delayVia: one request through a local http proxy, in milliseconds (-1 = no answer).
func delayVia(port int, timeout time.Duration) int64 {
	u, _ := url.Parse(fmt.Sprintf("http://127.0.0.1:%d", port))
	c := &http.Client{Timeout: timeout, Transport: &http.Transport{Proxy: http.ProxyURL(u), DisableKeepAlives: true}}
	t0 := time.Now()
	r, err := c.Get(testURL)
	if err != nil {
		return -1
	}
	io.Copy(io.Discard, io.LimitReader(r.Body, 4096))
	r.Body.Close()
	if r.StatusCode != 204 && r.StatusCode != 200 {
		return -1
	}
	ms := time.Since(t0).Milliseconds()
	if ms < 1 {
		ms = 1
	}
	return ms
}

// winConfig turns the app's config (made for Android's TUN) into a proxy config: local SOCKS + HTTP ports.
func winConfig(config string) ([]byte, error) {
	sp, hp := pickPorts()
	var c map[string]interface{}
	if err := json.Unmarshal([]byte(config), &c); err != nil {
		return nil, err
	}
	var ins []interface{}
	if a, ok := c["inbounds"].([]interface{}); ok {
		for _, x := range a {
			m, _ := x.(map[string]interface{})
			if m == nil {
				continue
			}
			p, _ := m["protocol"].(string)
			port, _ := m["port"].(float64)
			if p == "tun" || int(port) == 10808 || int(port) == 10809 || int(port) == sp || int(port) == hp {
				continue
			}
			ins = append(ins, m)
		}
	}
	sniff := map[string]interface{}{"enabled": true, "destOverride": []string{"http", "tls", "quic"}, "routeOnly": true}
	ins = append([]interface{}{
		map[string]interface{}{"tag": "socks-in", "listen": "127.0.0.1", "port": sp, "protocol": "socks",
			"settings": map[string]interface{}{"auth": "noauth", "udp": true}, "sniffing": sniff},
		map[string]interface{}{"tag": "http-in", "listen": "127.0.0.1", "port": hp, "protocol": "http",
			"settings": map[string]interface{}{}, "sniffing": sniff},
	}, ins...)
	c["inbounds"] = ins
	c["log"] = map[string]interface{}{"loglevel": "warning"}
	return json.MarshalIndent(c, "", " ")
}

func connect(config, name string) {
	if modePref() == "tun" {
		if c := service(); c != nil {
			stopCore()
			connectService(c, config, name)
			return
		}
	}
	disconnectService()
	connectProxy(config, name)
}

// connectProxy: Xray in this program + Windows' proxy setting (no service needed).
func connectProxy(config, name string) {
	my := atomic.AddInt64(&session, 1)
	go func() {
		connMu.Lock()
		defer connMu.Unlock()
		if atomic.LoadInt64(&session) != my {
			return
		}
		stopCore()
		curName = name
		setPref("last_name", name)
		setState("connecting")
		cfg, err := winConfig(config)
		if err != nil {
			setState("error:" + err.Error())
			return
		}
		cmd, _, err := startXray(cfg, "vpn", true)
		if err != nil {
			logf("core: %v", err)
			setState("error:" + err.Error())
			return
		}
		cmdMu.Lock()
		coreCmd = cmd
		cmdMu.Unlock()
		go func(c *proc) { // the core stopped by itself
			<-c.done
			cmdMu.Lock()
			mine := coreCmd == c
			if mine {
				coreCmd = nil
			}
			cmdMu.Unlock()
			if mine {
				logf("core exited: %v", c.cmd.ProcessState)
				proxyRestore()
				setState("error:هسته‌ی Xray متوقف شد")
			}
		}(cmd)
		if !waitPort(httpPort(), cmd, 10*time.Second) {
			if atomic.LoadInt64(&session) != my {
				return
			}
			stopCore()
			logf("core did not open port %d", httpPort())
			setState("error:هسته‌ی Xray اجرا نشد (لاگ را ببینید)")
			return
		}
		if atomic.LoadInt64(&session) != my {
			return
		}
		logf("core started")
		portMu.Lock()
		rp := relayPort
		portMu.Unlock()
		if err := proxyOn(fmt.Sprintf("127.0.0.1:%d", rp)); err != nil {
			logf("system proxy: %v", err)
		}
		if atomic.LoadInt64(&session) != my {
			proxyRestore()
			return
		}
		setState("checking")
		var ms int64 = -1
		for i := 0; i < 2 && ms <= 0 && atomic.LoadInt64(&session) == my; i++ {
			ms = delayVia(httpPort(), 10*time.Second)
			logf("ping %d ms", ms)
		}
		if atomic.LoadInt64(&session) != my {
			return
		}
		if ms > 0 {
			setState(fmt.Sprintf("connected:%d", ms))
		} else {
			setState("noping")
		}
	}()
}

func stopCore() {
	cmdMu.Lock()
	c := coreCmd
	coreCmd = nil
	cmdMu.Unlock()
	c.kill()
}

func disconnect() {
	disconnectService()
	atomic.AddInt64(&session, 1)
	stopCore()
	proxyRestore()
	if getState() != "disconnected" {
		setState("disconnected")
	}
}

/* ---------------- relay: counts the bytes for the speed / usage display ---------------- */

type countW struct {
	w io.Writer
	n *int64
}

func (c countW) Write(p []byte) (int, error) {
	n, err := c.w.Write(p)
	atomic.AddInt64(c.n, int64(n))
	return n, err
}

func relayServe() {
	ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", relayPort))
	if err != nil {
		logf("relay port %d: %v", relayPort, err)
		if ln, err = net.Listen("tcp", "127.0.0.1:0"); err != nil {
			logf("relay: %v", err)
			return
		}
		portMu.Lock()
		relayPort = ln.Addr().(*net.TCPAddr).Port
		portMu.Unlock()
		logf("relay on port %d", relayPort)
	}
	for {
		c, err := ln.Accept()
		if err != nil {
			time.Sleep(100 * time.Millisecond)
			continue
		}
		go func(c net.Conn) {
			defer c.Close()
			u, err := net.DialTimeout("tcp", fmt.Sprintf("127.0.0.1:%d", httpPort()), 3*time.Second)
			if err != nil {
				return
			}
			defer u.Close()
			done := make(chan struct{}, 2)
			go func() { io.Copy(countW{u, &txBytes}, c); u.(*net.TCPConn).CloseWrite(); done <- struct{}{} }()
			go func() { io.Copy(countW{c, &rxBytes}, u); c.(*net.TCPConn).CloseWrite(); done <- struct{}{} }()
			<-done
			<-done
		}(c)
	}
}

/* ---------------- real delay of one config (a temporary core) ---------------- */

var pingSem = make(chan struct{}, 8)

func freePort() int {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		return 20000 + rand.Intn(20000)
	}
	defer l.Close()
	return l.Addr().(*net.TCPAddr).Port
}

func realDelay(config string) (int64, error) {
	var c map[string]interface{}
	if err := json.Unmarshal([]byte(config), &c); err != nil {
		return -1, err
	}
	port := freePort()
	c["inbounds"] = []interface{}{map[string]interface{}{"tag": "test-in", "listen": "127.0.0.1", "port": port, "protocol": "http", "settings": map[string]interface{}{}}}
	delete(c, "routing")
	c["log"] = map[string]interface{}{"loglevel": "none"}
	b, _ := json.Marshal(c)
	cmd, _, err := startXray(b, "t"+strconv.Itoa(port), false)
	if err != nil {
		return -1, err
	}
	defer cmd.kill()
	if !waitPort(port, cmd, 5*time.Second) {
		return -1, nil
	}
	return delayVia(port, 8*time.Second), nil
}

func pingConfig(id, config, host string, port int) {
	go func() {
		pingSem <- struct{}{}
		ms, err := realDelay(config)
		<-pingSem
		if err != nil { // no core: just check the server answers
			logf("ping fallback %s: %v", id, err)
			ms = tcpTime(host, port, 3*time.Second)
		}
		js(fmt.Sprintf("window.__ping && window.__ping(%s,%d)", q(id), ms))
	}()
}

func tcpTime(host string, port int, d time.Duration) int64 {
	t0 := time.Now()
	c, err := net.DialTimeout("tcp", net.JoinHostPort(host, strconv.Itoa(port)), d)
	if err != nil {
		return -1
	}
	c.Close()
	ms := time.Since(t0).Milliseconds()
	if ms < 1 {
		ms = 1
	}
	return ms
}

func tcpPing(id, host string, port int) {
	go func() {
		js(fmt.Sprintf("window.__tping && window.__tping(%s,%d)", q(id), tcpTime(host, port, 3*time.Second)))
	}()
}

/* ---------------- clean-IP scanner, stage 1: TCP sweep (same as Android) ---------------- */

var scanSession int64

func scanStart(raw string) {
	my := atomic.AddInt64(&scanSession, 1)
	go func() {
		var o struct {
			Ranges  []string `json:"ranges"`
			Per     int      `json:"per"`
			Port    int      `json:"port"`
			Timeout int      `json:"timeout"`
			Threads int      `json:"threads"`
		}
		if err := json.Unmarshal([]byte(raw), &o); err != nil {
			js("window.__scanEv && window.__scanEv({error:" + q(err.Error()) + ",end:true})")
			return
		}
		clamp := func(v, lo, hi, def int) int {
			if v == 0 {
				v = def
			}
			if v < lo {
				return lo
			}
			if v > hi {
				return hi
			}
			return v
		}
		per := clamp(o.Per, 1, 8, 1)
		port := o.Port
		if port == 0 {
			port = 443
		}
		timeout := time.Duration(clamp(o.Timeout, 300, 4000, 1000)) * time.Millisecond
		threads := clamp(o.Threads, 4, 128, 64)
		var ips []string
		for _, r := range o.Ranges {
			_, n, err := net.ParseCIDR(strings.TrimSpace(r))
			if err != nil || n.IP.To4() == nil {
				continue
			}
			ones, _ := n.Mask.Size()
			if ones < 8 {
				continue
			}
			b := n.IP.To4()
			base := uint32(b[0])<<24 | uint32(b[1])<<16 | uint32(b[2])<<8 | uint32(b[3])
			size := uint32(1) << uint(32-ones)
			blocks, in := size/256, size
			if blocks < 1 {
				blocks = 1
			}
			if in > 256 {
				in = 256
			}
			for bl := uint32(0); bl < blocks; bl++ {
				for k := 0; k < per; k++ {
					off := uint32(0)
					if in > 2 {
						off = 1 + uint32(rand.Intn(int(in)-2))
					}
					ip := base + bl*256 + off
					ips = append(ips, fmt.Sprintf("%d.%d.%d.%d", ip>>24, ip>>16&255, ip>>8&255, ip&255))
				}
			}
		}
		rand.Shuffle(len(ips), func(i, j int) { ips[i], ips[j] = ips[j], ips[i] })
		total := len(ips)
		logf("scan: %d addresses, %d threads", total, threads)
		var done int64
		var fmu sync.Mutex
		var found []string
		jobs := make(chan string)
		var wg sync.WaitGroup
		for t := 0; t < threads; t++ {
			wg.Add(1)
			go func() {
				defer wg.Done()
				for ip := range jobs {
					if atomic.LoadInt64(&scanSession) == my {
						if ms := tcpTime(ip, port, timeout); ms > 0 {
							fmu.Lock()
							found = append(found, fmt.Sprintf("[%q,%d]", ip, ms))
							fmu.Unlock()
						}
					}
					atomic.AddInt64(&done, 1)
				}
			}()
		}
		fin := make(chan struct{})
		go func() {
			for _, ip := range ips {
				if atomic.LoadInt64(&scanSession) != my {
					break
				}
				jobs <- ip
			}
			close(jobs)
			wg.Wait()
			close(fin)
		}()
		tick := time.NewTicker(400 * time.Millisecond)
		defer tick.Stop()
		for {
			end := false
			select {
			case <-fin:
				end = true
			case <-tick.C:
			}
			if atomic.LoadInt64(&scanSession) != my {
				return
			}
			fmu.Lock()
			f := strings.Join(found, ",")
			found = nil
			fmu.Unlock()
			js(fmt.Sprintf("window.__scanEv && window.__scanEv({done:%d,total:%d,found:[%s],end:%v})", atomic.LoadInt64(&done), total, f, end))
			if end {
				return
			}
		}
	}()
}

func scanStop() { atomic.AddInt64(&scanSession, 1) }
