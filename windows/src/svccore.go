package main

// The NF VPN service (runs as SYSTEM, installed by the setup): full-system VPN through Xray's TUN, with Windows
// Filtering Platform rules (Xray's autoSystemWfpBlockLeak) so no program can reach the internet - or a DNS server -
// outside the tunnel while it is on. The window (running as the normal user) controls it over 127.0.0.1 with a key
// that only local accounts can read.
//
// Security: the window can only hand over servers (outbounds), DNS and routing. Everything that could touch files or
// run with SYSTEM's rights (log files, certificate / key files, TLS key logs, external rule files, API, inbounds) is
// stripped, and the service writes the inbounds itself.

import (
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

const (
	svcName    = "NFVPN"
	svcPort    = 47619
	tunName    = "NF VPN"
	tunGateway = "172.19.0.1/30"
)

type svcT struct {
	mu       sync.Mutex
	state    string
	name     string
	want     bool
	strict   bool
	cfg      []byte
	p        *proc
	testPort int
	session  int64
	fails    []time.Time
	rx0, tx0 uint64
	errText  string
}

var S = &svcT{state: "disconnected"}

func (s *svcT) set(st string) {
	s.state = st
	logf("svc state: %s", st)
}

/* ---------------- config: only servers, DNS and routing come from the window ---------------- */

var denyKeys = map[string]bool{
	"certificates": true, "certificateFile": true, "keyFile": true, "certificate": true,
	"masterKeyLog": true, "access": true, "error": true, "dnsLog": true, "file": true, "path_file": true,
}

var okProtocols = map[string]bool{
	"vless": true, "vmess": true, "trojan": true, "shadowsocks": true, "freedom": true, "blackhole": true,
	"dns": true, "socks": true, "http": true, "wireguard": true, "hysteria": true,
}

// scrub drops keys that name files, and rule entries that load external files.
func scrub(v interface{}) interface{} {
	switch t := v.(type) {
	case map[string]interface{}:
		out := map[string]interface{}{}
		for k, x := range t {
			if denyKeys[k] {
				continue
			}
			out[k] = scrub(x)
		}
		return out
	case []interface{}:
		out := make([]interface{}, 0, len(t))
		for _, x := range t {
			if s, ok := x.(string); ok {
				l := strings.ToLower(strings.TrimSpace(s))
				if strings.HasPrefix(l, "ext:") || strings.HasPrefix(l, "file:") || strings.HasPrefix(l, "ext-") {
					continue
				}
			}
			out = append(out, scrub(x))
		}
		return out
	case string:
		l := strings.ToLower(strings.TrimSpace(t))
		if strings.HasPrefix(l, "ext:") || strings.HasPrefix(l, "file:") {
			return ""
		}
		return t
	default:
		return v
	}
}

func intOf(v interface{}) int {
	f, _ := v.(float64)
	return int(f)
}

// tunConfig builds the config the service runs.
func tunConfig(raw []byte, strict bool, testPort int) ([]byte, error) {
	var in map[string]interface{}
	if err := json.Unmarshal(raw, &in); err != nil {
		return nil, fmt.Errorf("config: %v", err)
	}
	obs, _ := in["outbounds"].([]interface{})
	var outs []interface{}
	for _, o := range obs {
		m, _ := o.(map[string]interface{})
		if m == nil {
			continue
		}
		p, _ := m["protocol"].(string)
		if !okProtocols[p] {
			return nil, fmt.Errorf("outbound protocol %q is not allowed", p)
		}
		delete(m, "sendThrough")
		outs = append(outs, scrub(m))
	}
	if len(outs) == 0 {
		return nil, errors.New("config has no servers")
	}
	mtu := 1500
	var shares []interface{}
	if ins, ok := in["inbounds"].([]interface{}); ok {
		for _, x := range ins {
			m, _ := x.(map[string]interface{})
			if m == nil {
				continue
			}
			p, _ := m["protocol"].(string)
			if p == "tun" {
				if st, ok := m["settings"].(map[string]interface{}); ok {
					if v := intOf(st["mtu"]); v >= 1280 && v <= 9000 {
						mtu = v
					}
				}
				continue
			}
			listen, _ := m["listen"].(string)
			port := intOf(m["port"])
			// "share with other devices": a plain proxy on the local network, nothing else
			if (p == "http" || p == "socks") && listen == "0.0.0.0" && port >= 1024 && port <= 65535 && port != testPort {
				tag, _ := m["tag"].(string)
				st := map[string]interface{}{}
				if p == "socks" {
					st["auth"] = "noauth"
					st["udp"] = true
				}
				shares = append(shares, map[string]interface{}{"tag": trim(tag, 40), "listen": "0.0.0.0", "port": port, "protocol": p,
					"settings": st, "sniffing": map[string]interface{}{"enabled": true, "destOverride": []string{"http", "tls", "quic"}, "routeOnly": true}})
			}
		}
	}
	leaks := []string{"dns", "misconfigtun"}
	if strict {
		leaks = []string{"allexceptlan", "misconfigtun"}
	}
	sniff := map[string]interface{}{"enabled": true, "destOverride": []string{"http", "tls", "quic"}, "routeOnly": true}
	inbounds := []interface{}{
		map[string]interface{}{"tag": "tun-in", "protocol": "tun", "port": 0, "sniffing": sniff,
			"settings": map[string]interface{}{
				"name": tunName, "mtu": mtu, "gateway": []string{tunGateway},
				"dns":                    []string{"1.1.1.1", "8.8.8.8"},
				"autoSystemRoutingTable": []string{"0.0.0.0/0"},
				"autoOutboundsInterface": "auto",
				"autoSystemWfpBlockLeak": leaks,
			}},
		map[string]interface{}{"tag": "test-in", "listen": "127.0.0.1", "port": testPort, "protocol": "http", "settings": map[string]interface{}{}},
	}
	inbounds = append(inbounds, shares...)
	out := map[string]interface{}{
		"log":       map[string]interface{}{"loglevel": "warning"},
		"inbounds":  inbounds,
		"outbounds": outs,
	}
	if d, ok := in["dns"].(map[string]interface{}); ok {
		out["dns"] = scrub(d)
	}
	if r, ok := in["routing"].(map[string]interface{}); ok {
		out["routing"] = scrub(r)
	}
	if p, ok := in["policy"].(map[string]interface{}); ok {
		if lv, ok := p["levels"].(map[string]interface{}); ok {
			out["policy"] = map[string]interface{}{"levels": scrub(lv)}
		}
	}
	return json.MarshalIndent(out, "", " ")
}

/* ---------------- running Xray ---------------- */

func (s *svcT) start(raw []byte, name string, strict bool) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	port := freePort()
	cfg, err := tunConfig(raw, strict, port)
	if err != nil {
		return err
	}
	s.session++
	s.stopLocked()
	s.cfg, s.name, s.strict, s.want, s.testPort, s.fails, s.errText = cfg, name, strict, true, port, nil, ""
	s.set("connecting")
	go s.run(s.session)
	return nil
}

func (s *svcT) stopLocked() {
	if s.p != nil {
		s.p.kill()
		<-waitOr(s.p.done, 5*time.Second)
		s.p = nil
	}
}

func waitOr(ch chan struct{}, d time.Duration) chan struct{} {
	out := make(chan struct{})
	go func() {
		select {
		case <-ch:
		case <-time.After(d):
		}
		close(out)
	}()
	return out
}

func (s *svcT) stop() {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.session++
	s.want = false
	s.stopLocked()
	s.set("disconnected")
}

// run starts the core and keeps it running (restarts it if it stops by itself).
func (s *svcT) run(my int64) {
	for {
		s.mu.Lock()
		if s.session != my || !s.want {
			s.mu.Unlock()
			return
		}
		cfg, port := s.cfg, s.testPort
		s.mu.Unlock()
		p, _, err := startXrayIn(cfg, "vpn", "")
		if err != nil {
			s.fail(my, err.Error())
			return
		}
		s.mu.Lock()
		if s.session != my {
			s.mu.Unlock()
			p.kill()
			return
		}
		s.p = p
		s.mu.Unlock()
		if waitPort(port, p, 25*time.Second) {
			s.mu.Lock()
			if s.session == my {
				s.set("checking")
			}
			s.mu.Unlock()
			var ms int64 = -1
			for i := 0; i < 3 && ms <= 0; i++ {
				ms = delayVia(port, 10*time.Second)
				if !p.alive() {
					break
				}
			}
			s.mu.Lock()
			if s.session == my && p.alive() {
				s.rx0, s.tx0 = ifaceBytes(tunName)
				if ms > 0 {
					s.set(fmt.Sprintf("connected:%d", ms))
				} else {
					s.set("noping")
				}
			}
			s.mu.Unlock()
		}
		<-p.done
		s.mu.Lock()
		if s.session != my || !s.want {
			s.mu.Unlock()
			return
		}
		now := time.Now()
		s.fails = append(s.fails, now)
		recent := 0
		for _, t := range s.fails {
			if now.Sub(t) < 90*time.Second {
				recent++
			}
		}
		s.set("connecting")
		s.mu.Unlock()
		if recent >= 3 {
			s.fail(my, lastCoreError())
			return
		}
		logf("core stopped; restarting")
		time.Sleep(time.Second)
	}
}

func (s *svcT) fail(my int64, msg string) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.session != my {
		return
	}
	s.want = false
	s.errText = msg
	s.set("error:" + msg)
}

func lastCoreError() string {
	t := logText()
	lines := strings.Split(strings.TrimSpace(t), "\n")
	for i := len(lines) - 1; i >= 0 && i > len(lines)-40; i-- {
		l := lines[i]
		if strings.Contains(l, "xray:") && (strings.Contains(strings.ToLower(l), "fail") || strings.Contains(strings.ToLower(l), "error")) {
			if j := strings.Index(l, "xray:"); j >= 0 {
				return "هسته اجرا نشد: " + trim(strings.TrimSpace(l[j+5:]), 160)
			}
		}
	}
	return "هسته‌ی Xray چند بار پشت سر هم متوقف شد (گزارش اتصال را ببینید)"
}

/* ---------------- control (the window talks to this) ---------------- */

var svcKey string

func svcHandler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != fmt.Sprintf("127.0.0.1:%d", svcPort) || subtle.ConstantTimeCompare([]byte(r.Header.Get("X-Key")), []byte(svcKey)) != 1 {
			http.Error(w, "forbidden", 403)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		reply := func(v interface{}) { b, _ := json.Marshal(v); w.Write(b) }
		switch r.URL.Path {
		case "/state":
			S.mu.Lock()
			st := map[string]interface{}{"state": S.state, "name": S.name, "strict": S.strict}
			S.mu.Unlock()
			if strings.HasPrefix(st["state"].(string), "connected") || st["state"] == "noping" {
				rx, tx := ifaceBytes(tunName)
				S.mu.Lock()
				if rx >= S.rx0 && tx >= S.tx0 {
					st["rx"], st["tx"] = rx-S.rx0, tx-S.tx0 // what goes into the tunnel = what the computer sends
				}
				S.mu.Unlock()
			}
			reply(st)
		case "/start":
			if r.Method != "POST" {
				http.Error(w, "method", 405)
				return
			}
			var req struct {
				Config string `json:"config"`
				Name   string `json:"name"`
				Strict bool   `json:"strict"`
			}
			if err := json.NewDecoder(io.LimitReader(r.Body, 2<<20)).Decode(&req); err != nil {
				http.Error(w, "bad", 400)
				return
			}
			if err := S.start([]byte(req.Config), trim(req.Name, 80), req.Strict); err != nil {
				reply(map[string]string{"error": err.Error()})
				return
			}
			reply(map[string]bool{"ok": true})
		case "/stop":
			if r.Method != "POST" {
				http.Error(w, "method", 405)
				return
			}
			S.stop()
			reply(map[string]bool{"ok": true})
		case "/log":
			reply(map[string]string{"log": logText()})
		default:
			http.NotFound(w, r)
		}
	})
}

// svcServe runs the control server until stop is closed.
func svcServe(stop chan struct{}) error {
	dir := svcDataDir()
	if err := prepareDataDir(dir); err != nil {
		return err
	}
	svcKey = randHex(32)
	if err := writeKey(filepath.Join(dir, "ctl.key"), svcKey); err != nil {
		return err
	}
	ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", svcPort))
	if err != nil {
		return err
	}
	srv := &http.Server{Handler: svcHandler(), ReadHeaderTimeout: 10 * time.Second}
	go srv.Serve(ln)
	logf("service ready")
	<-stop
	S.stop()
	srv.Close()
	return nil
}

/* ---------------- the window side ---------------- */

type svcClient struct {
	key string
}

func svcConnect() *svcClient {
	b, err := os.ReadFile(filepath.Join(svcDataDir(), "ctl.key"))
	if err != nil || len(strings.TrimSpace(string(b))) < 32 {
		return nil
	}
	c := &svcClient{key: strings.TrimSpace(string(b))}
	if _, err := c.call("GET", "/state", nil); err != nil {
		return nil
	}
	return c
}

func (c *svcClient) call(method, path string, body interface{}) (map[string]interface{}, error) {
	var rd io.Reader
	if body != nil {
		b, _ := json.Marshal(body)
		rd = strings.NewReader(string(b))
	}
	req, _ := http.NewRequest(method, fmt.Sprintf("http://127.0.0.1:%d%s", svcPort, path), rd)
	req.Header.Set("X-Key", c.key)
	hc := &http.Client{Timeout: 15 * time.Second, Transport: &http.Transport{Proxy: nil}}
	r, err := hc.Do(req)
	if err != nil {
		return nil, err
	}
	defer r.Body.Close()
	if r.StatusCode != 200 {
		return nil, fmt.Errorf("service: http %d", r.StatusCode)
	}
	var out map[string]interface{}
	err = json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(&out)
	return out, err
}
