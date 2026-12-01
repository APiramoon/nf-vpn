package main

// How the window connects: through the NF VPN service (full system, nothing leaks) when the program was installed
// with the setup, otherwise with Windows' proxy setting (portable use).

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

var (
	svcMu     sync.Mutex
	svcCli    *svcClient
	svcActive int32 // 1 while the current connection runs in the service
	svcRx     uint64
	svcTx     uint64
)

func service() *svcClient {
	svcMu.Lock()
	defer svcMu.Unlock()
	if svcCli != nil {
		if _, err := svcCli.call("GET", "/state", nil); err == nil {
			return svcCli
		}
	}
	svcCli = svcConnect()
	return svcCli
}

func modePref() string { // "tun" | "proxy"
	if pref("mode") == "proxy" {
		return "proxy"
	}
	return "tun"
}

func strictPref() bool { return pref("strict") != "0" }

func connectService(c *svcClient, config, name string) {
	my := atomic.AddInt64(&session, 1)
	atomic.StoreInt32(&svcActive, 1)
	proxyRestore() // never both
	curName = name
	setPref("last_name", name)
	setState("connecting")
	go func() {
		r, err := c.call("POST", "/start", map[string]interface{}{"config": config, "name": name, "strict": strictPref()})
		if atomic.LoadInt64(&session) != my {
			return
		}
		if err != nil {
			setState("error:سرویس NF VPN جواب نداد؛ برنامه رو دوباره نصب کن (" + err.Error() + ")")
			return
		}
		if e, _ := r["error"].(string); e != "" {
			setState("error:" + e)
			return
		}
		if final, reached := svcPoll(c, my); strings.HasPrefix(final, "error") && !reached && atomic.LoadInt64(&session) == my {
			// the full-system mode could not start here (driver, old Windows…): connect with the proxy instead
			logf("full-system mode failed (%s); using proxy mode", final)
			atomic.StoreInt32(&svcActive, 0)
			js(`try{toast(T("حالت «کل سیستم» روی این ویندوز اجرا نشد؛ با حالت پروکسی وصل شدی"))}catch(e){}`)
			connectProxy(config, name)
		}
	}()
}

// svcPoll mirrors the service's state into the window until this connection ends. It returns the last state and
// whether the connection ever came up.
func svcPoll(c *svcClient, my int64) (string, bool) {
	last := ""
	bad := 0
	reached := false
	for atomic.LoadInt64(&session) == my {
		r, err := c.call("GET", "/state", nil)
		if err != nil {
			if bad++; bad > 8 {
				setState("error:ارتباط با سرویس NF VPN قطع شد")
				return "error", reached
			}
			time.Sleep(time.Second)
			continue
		}
		bad = 0
		st, _ := r["state"].(string)
		if rx, ok := r["rx"].(float64); ok {
			atomic.StoreUint64(&svcRx, uint64(rx))
			tx, _ := r["tx"].(float64)
			atomic.StoreUint64(&svcTx, uint64(tx))
		}
		if strings.HasPrefix(st, "connected") || st == "noping" {
			reached = true
		}
		if strings.HasPrefix(st, "error") && !reached {
			return st, false // the caller decides (falls back to proxy mode)
		}
		if st != last && atomic.LoadInt64(&session) == my {
			last = st
			setState(st)
		}
		if st == "disconnected" || strings.HasPrefix(st, "error") {
			return st, reached
		}
		time.Sleep(800 * time.Millisecond)
	}
	return last, reached
}

// adoptService: the window opened while the service is already connected (e.g. after the window was reopened).
func adoptService() {
	c := service()
	if c == nil {
		return
	}
	r, err := c.call("GET", "/state", nil)
	if err != nil {
		return
	}
	st, _ := r["state"].(string)
	if st == "disconnected" || st == "" || strings.HasPrefix(st, "error") {
		return
	}
	curName, _ = r["name"].(string)
	my := atomic.AddInt64(&session, 1)
	atomic.StoreInt32(&svcActive, 1)
	go func() {
		if st, _ := svcPoll(c, my); strings.HasPrefix(st, "error") {
			setState(st)
		}
	}()
}

func disconnectService() {
	if atomic.LoadInt32(&svcActive) == 0 {
		return
	}
	atomic.StoreInt32(&svcActive, 0)
	if c := service(); c != nil {
		_, _ = c.call("POST", "/stop", nil)
	}
	atomic.StoreUint64(&svcRx, 0)
	atomic.StoreUint64(&svcTx, 0)
}

/* ---------------- the address websites see ---------------- */

type ipInfo struct {
	IP      string `json:"ip"`
	Country string `json:"country"`
	Code    string `json:"country_code"`
	City    string `json:"city"`
	ISP     string `json:"isp"`
	Flag    string `json:"flag"`
	VPN     bool   `json:"vpn"`
	Mode    string `json:"mode"`
}

var ipSeq int64

func lookupIP(viaProxy bool) (*ipInfo, error) {
	c := client(normTLS, viaProxy, 12*time.Second)
	req, _ := http.NewRequest("GET", "https://ipwho.is/?fields=ip,country,country_code,city,connection,flag", nil)
	req.Header.Set("User-Agent", "Mozilla/5.0 NFVPN")
	r, err := c.Do(req)
	if err != nil {
		return nil, err
	}
	defer r.Body.Close()
	var j struct {
		IP         string `json:"ip"`
		Country    string `json:"country"`
		Code       string `json:"country_code"`
		City       string `json:"city"`
		Connection struct {
			ISP string `json:"isp"`
			Org string `json:"org"`
		} `json:"connection"`
		Flag struct {
			Emoji string `json:"emoji"`
		} `json:"flag"`
	}
	if err := json.NewDecoder(io.LimitReader(r.Body, 1<<20)).Decode(&j); err != nil || j.IP == "" {
		return nil, fmt.Errorf("ip lookup failed")
	}
	isp := j.Connection.ISP
	if isp == "" {
		isp = j.Connection.Org
	}
	return &ipInfo{IP: j.IP, Country: j.Country, Code: j.Code, City: j.City, ISP: isp, Flag: j.Flag.Emoji}, nil
}

// publicIP shows the current public address in the window (through the tunnel when connected).
func publicIP() {
	my := atomic.AddInt64(&ipSeq, 1)
	time.Sleep(600 * time.Millisecond)
	on := vpnOn()
	viaProxy := on && atomic.LoadInt32(&svcActive) == 0 // proxy mode: ask through the proxy; TUN: everything goes in
	var info *ipInfo
	var err error
	for i := 0; i < 3; i++ {
		if info, err = lookupIP(viaProxy); err == nil {
			break
		}
		time.Sleep(1500 * time.Millisecond)
	}
	if atomic.LoadInt64(&ipSeq) != my {
		return
	}
	if err != nil {
		js(`window.__nfIp && window.__nfIp(null)`)
		return
	}
	info.VPN = on
	if atomic.LoadInt32(&svcActive) == 1 {
		info.Mode = "tun"
	} else if on {
		info.Mode = "proxy"
	}
	b, _ := json.Marshal(info)
	js("window.__nfIp && window.__nfIp(" + string(b) + ")")
}

/* ---------------- leak test: which DNS servers answer for this computer ---------------- */

func leakTest(id string) {
	go func() {
		out := map[string]interface{}{}
		on := vpnOn()
		via := on && atomic.LoadInt32(&svcActive) == 0
		if info, err := lookupIP(via); err == nil {
			out["ip"] = info
		}
		// bash.ws: we look up random names under a test id; the service then tells which resolvers asked for them
		c := client(normTLS, via, 15*time.Second)
		get := func(u string) ([]byte, error) {
			r, err := c.Get(u)
			if err != nil {
				return nil, err
			}
			defer r.Body.Close()
			return io.ReadAll(io.LimitReader(r.Body, 1<<20))
		}
		idb, err := get("https://bash.ws/id")
		tid := strings.TrimSpace(string(idb))
		if err == nil && len(tid) > 3 && len(tid) < 40 {
			res := &net.Resolver{}
			if via { // proxy mode: programs use Windows' DNS, which is exactly what may leak
				res = net.DefaultResolver
			}
			var wg sync.WaitGroup
			for i := 1; i <= 10; i++ {
				wg.Add(1)
				go func(i int) {
					defer wg.Done()
					ctx, cancel := context.WithTimeout(context.Background(), 4*time.Second)
					defer cancel()
					_, _ = res.LookupHost(ctx, fmt.Sprintf("%d.%s.bash.ws", i, tid))
				}(i)
			}
			wg.Wait()
			time.Sleep(1500 * time.Millisecond)
			if b, err := get("https://bash.ws/dnsleak/test/" + tid + "?json"); err == nil {
				var rows []map[string]interface{}
				if json.Unmarshal(b, &rows) == nil {
					var dns []map[string]string
					for _, r := range rows {
						if t, _ := r["type"].(string); t == "dns" {
							s := func(k string) string { v, _ := r[k].(string); return v }
							dns = append(dns, map[string]string{"ip": s("ip"), "country": s("country_name"), "code": s("country"), "isp": s("asn")})
						}
					}
					out["dns"] = dns
				}
			}
		} else {
			out["dnsError"] = "سرویس تست DNS در دسترس نبود"
		}
		out["vpn"] = on
		if atomic.LoadInt32(&svcActive) == 1 {
			out["mode"] = "tun"
			out["strict"] = strictPref()
		} else if on {
			out["mode"] = "proxy"
		}
		b, _ := json.Marshal(out)
		js(fmt.Sprintf("window.__nfLeak && window.__nfLeak(%s,%s)", q(id), string(b)))
	}()
}

/* ---------------- Windows settings (for the window's own sheet) ---------------- */

func winGet() string {
	c := service()
	out := map[string]interface{}{
		"mode": modePref(), "strict": strictPref(), "service": c != nil, "startup": startupOn(),
		"active": map[bool]string{true: "tun", false: "proxy"}[atomic.LoadInt32(&svcActive) == 1],
	}
	b, _ := json.Marshal(out)
	return string(b)
}

func winSet(k, v string) string {
	switch k {
	case "mode":
		if v == "proxy" || v == "tun" {
			setPref("mode", v)
		}
	case "strict":
		if v == "0" {
			setPref("strict", "0")
		} else {
			setPref("strict", "1")
		}
	case "startup":
		setStartup(v == "1")
	}
	return winGet()
}
