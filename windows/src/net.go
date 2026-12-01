package main

import (
	"bytes"
	"crypto/sha1"
	"crypto/tls"
	"crypto/x509"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"
)

var (
	pinRaw   []byte         // our server's own certificate (direct connection)
	roots    *x509.CertPool // the system's roots + extra_roots.pem (through Cloudflare / subscription links)
	srvTLS   *tls.Config
	normTLS  *tls.Config
	apiAgent string
)

func initTLS() error {
	// server.pem: the server's own certificate (optional: without it only normally valid certificates are accepted)
	if b, err := os.ReadFile(filepath.Join(appDir, "server.pem")); err == nil {
		if blk, _ := pem.Decode(b); blk != nil {
			pinRaw = blk.Bytes
		}
	}
	var err error
	roots, err = x509.SystemCertPool()
	if err != nil || roots == nil {
		roots = x509.NewCertPool()
	}
	if extra, e := os.ReadFile(filepath.Join(appDir, "extra_roots.pem")); e == nil {
		roots.AppendCertsFromPEM(extra)
	}
	normTLS = &tls.Config{RootCAs: roots, MinVersion: tls.VersionTLS12}
	srvTLS = &tls.Config{
		MinVersion:         tls.VersionTLS12,
		InsecureSkipVerify: true, // checked just below: our pinned certificate, or a normally valid one
		VerifyConnection: func(cs tls.ConnectionState) error {
			if len(cs.PeerCertificates) == 0 {
				return errors.New("no certificate")
			}
			if pinRaw != nil && bytes.Equal(cs.PeerCertificates[0].Raw, pinRaw) {
				return nil
			}
			opts := x509.VerifyOptions{Roots: roots, DNSName: cs.ServerName, Intermediates: x509.NewCertPool()}
			for _, c := range cs.PeerCertificates[1:] {
				opts.Intermediates.AddCert(c)
			}
			_, err := cs.PeerCertificates[0].Verify(opts)
			return err
		},
	}
	apiAgent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 NUFiLTER-Windows/" + runtime.GOARCH
	return nil
}

// client: nil proxy = our own connection (this program never goes through the system proxy it sets).
func client(tc *tls.Config, viaVPN bool, timeout time.Duration) *http.Client {
	tr := &http.Transport{
		Proxy:               nil,
		TLSClientConfig:     tc,
		DialContext:         (&net.Dialer{Timeout: 15 * time.Second}).DialContext,
		TLSHandshakeTimeout: 15 * time.Second,
		DisableKeepAlives:   true,
		ForceAttemptHTTP2:   false,
	}
	if viaVPN {
		u, _ := url.Parse(fmt.Sprintf("http://127.0.0.1:%d", httpPort()))
		tr.Proxy = http.ProxyURL(u)
	}
	return &http.Client{Transport: tr, Timeout: timeout}
}

func srvDo(method, path string, body []byte, viaVPN bool) (int, []byte, error) {
	req, err := http.NewRequest(method, srvBase+path, bytes.NewReader(body))
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Content-Type", "application/json; charset=utf-8")
	req.Header.Set("X-Device", deviceID())
	req.Header.Set("User-Agent", apiAgent)
	r, err := client(srvTLS, viaVPN, 30*time.Second).Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer r.Body.Close()
	b, err := io.ReadAll(io.LimitReader(r.Body, 32<<20))
	return r.StatusCode, b, err
}

// apiRequest = Android's Bridge.request: the answer comes back in window.__bridgeResp(id, code, text).
func apiRequest(id, method, path, body string) {
	go func() {
		if path == "/free/api/config" { // tell the server this is the Windows app
			body = strings.Replace(body, `"platform":"android"`, `"platform":"windows"`, 1)
		}
		code, b, err := srvDo(method, path, []byte(body), false)
		text := string(b)
		if err != nil {
			logf("request %s failed: %v", path, err)
			if vpnOn() { // the server may only be reachable through the VPN
				if c2, b2, e2 := srvDo(method, path, []byte(body), true); e2 == nil {
					code, text, err = c2, string(b2), nil
				}
			}
		}
		if err != nil {
			o, _ := json.Marshal(map[string]string{"error": "ارتباط با سرور برقرار نشد", "detail": err.Error()})
			code, text = 0, string(o)
		}
		if text == "" {
			text = "{}"
		}
		js(fmt.Sprintf("window.__bridgeResp(%s,%d,%s)", q(id), code, q(text)))
	}()
}

/* ---------------- pictures from our server ---------------- */

func imagePath(raw string) string {
	u, err := url.Parse(raw)
	if err != nil || u.Scheme != "https" {
		return ""
	}
	b, _ := url.Parse(srvBase)
	if !strings.EqualFold(u.Hostname(), b.Hostname()) || strings.Contains(u.Path, "..") {
		return ""
	}
	p := u.Path
	if strings.HasPrefix(p, "/free/bg/") || strings.HasPrefix(p, "/free/popimg/") || strings.HasPrefix(p, "/news/img/") || p == "/logo.png" {
		if u.RawQuery != "" {
			p += "?" + u.RawQuery
		}
		return p
	}
	return ""
}

func serverImage(path string) ([]byte, error) {
	dir := filepath.Join(dataDir, "img")
	_ = os.MkdirAll(dir, 0o755)
	h := sha1.Sum([]byte(path))
	f := filepath.Join(dir, hex.EncodeToString(h[:]))
	if d, err := os.ReadFile(f); err == nil && len(d) > 0 {
		return d, nil
	}
	code, d, err := srvDo("GET", path, nil, false)
	if (err != nil || code != 200) && vpnOn() {
		code, d, err = srvDo("GET", path, nil, true)
	}
	if err != nil {
		return nil, err
	}
	if code != 200 || len(d) < 64 {
		return nil, fmt.Errorf("http %d", code)
	}
	_ = os.WriteFile(f+".part", d, 0o644)
	_ = os.Rename(f+".part", f)
	return d, nil
}

func imgMime(d []byte) string {
	if len(d) > 3 && d[0] == 0x89 {
		return "image/png"
	}
	if len(d) > 12 && d[8] == 'W' && d[9] == 'E' {
		return "image/webp"
	}
	return "image/jpeg"
}

func loadImg(id, raw string) {
	go func() {
		out := ""
		if p := imagePath(raw); p != "" {
			if d, err := serverImage(p); err == nil {
				out = "data:" + imgMime(d) + ";base64," + base64.StdEncoding.EncodeToString(d)
			} else {
				logf("image: %v", err)
			}
		}
		js(fmt.Sprintf("window.__imgResp && window.__imgResp(%s,%s)", q(id), q(out)))
	}()
}

/* ---------------- subscription links (any panel) ---------------- */

func fetchSub(id, raw string) {
	go func() {
		out := map[string]interface{}{}
		errs := ""
		for attempt := 0; attempt < 2; attempt++ {
			via := attempt == 1
			if via && !vpnOn() {
				break
			}
			req, err := http.NewRequest("GET", raw, nil)
			if err != nil {
				errs = err.Error()
				break
			}
			req.Header.Set("User-Agent", "v2rayNG/1.8.5") // panels answer plain links to this client
			req.Header.Set("Accept", "*/*")
			r, err := client(normTLS, via, 25*time.Second).Do(req)
			if err != nil {
				errs = err.Error()
				continue
			}
			b, _ := io.ReadAll(io.LimitReader(r.Body, 4<<20))
			r.Body.Close()
			out["code"] = r.StatusCode
			out["body"] = string(b)
			out["info"] = r.Header.Get("subscription-userinfo")
			out["title"] = r.Header.Get("profile-title")
			if via {
				out["via"] = "vpn"
			} else {
				out["via"] = "direct"
			}
			if r.StatusCode < 400 {
				break
			}
		}
		if _, ok := out["code"]; !ok {
			out["code"] = 0
		}
		out["err"] = errs
		logf("sub fetch: %v %v %s", out["code"], out["via"], errs)
		b, _ := json.Marshal(out)
		js(fmt.Sprintf("window.__subres && window.__subres(%s,%s)", q(id), q(string(b))))
	}()
}

/* ---------------- who provides this computer's internet ---------------- */

func ispInfo(id string) {
	go func() {
		out := "{}"
		for _, u := range []string{"https://ipwho.is/?fields=ip,connection", "https://ipinfo.io/json"} {
			req, _ := http.NewRequest("GET", u, nil)
			req.Header.Set("User-Agent", "Mozilla/5.0 NFVPN")
			r, err := client(normTLS, false, 10*time.Second).Do(req)
			if err != nil {
				logf("isp lookup %s: %v", u, err)
				continue
			}
			b, _ := io.ReadAll(io.LimitReader(r.Body, 1<<20))
			r.Body.Close()
			if r.StatusCode == 200 {
				out = string(b)
				break
			}
		}
		js(fmt.Sprintf("window.__ispResp && window.__ispResp(%s,%s)", q(id), q(out)))
	}()
}

// localIPs: this computer's local network addresses, for sharing the VPN with phones on the same Wi-Fi.
func localIPs() string {
	type ent struct {
		If string `json:"if"`
		IP string `json:"ip"`
	}
	out := []ent{}
	ifs, _ := net.Interfaces()
	for _, ni := range ifs {
		if ni.Flags&net.FlagUp == 0 || ni.Flags&net.FlagLoopback != 0 {
			continue
		}
		lname := strings.ToLower(ni.Name)
		if strings.Contains(lname, "vethernet") || strings.Contains(lname, "virtualbox") || strings.Contains(lname, "vmware") || strings.Contains(lname, "wsl") {
			continue
		}
		addrs, _ := ni.Addrs()
		for _, a := range addrs {
			ipn, ok := a.(*net.IPNet)
			if !ok || ipn.IP.To4() == nil || !ipn.IP.IsPrivate() {
				continue
			}
			out = append(out, ent{ni.Name, ipn.IP.String()})
		}
	}
	b, _ := json.Marshal(out)
	return string(b)
}
