// NF VPN Setup: installs / updates / removes NF VPN for Windows.
//
// The program files travel inside this exe: a zip appended to it, followed by a 32-byte footer
// ("NFVPN-PAYLOAD-v1" + 8 bytes offset + 8 bytes size, little endian). The same exe, without the payload, is kept in
// the install folder as "Uninstall NF VPN.exe".
//
// The screens are a small page (setup.html) shown in an Edge "app" window, like the program itself.
package main

import (
	"archive/zip"
	"bytes"
	"crypto/rand"
	_ "embed"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"
)

//go:embed setup.html
var pageHTML string

//go:embed logo.png
var logoPNG []byte

//go:embed PlexArabic-400.woff
var font400 []byte

//go:embed PlexArabic-700.woff
var font700 []byte

const magic = "NFVPN-PAYLOAD-v1"

var (
	uninstallMode bool
	silent        bool
	token         string
	payload       *zip.Reader
	payloadAt     int64 // where the payload starts = size of the bare setup program
	version       = "—"
)

type job struct {
	mu      sync.Mutex
	running bool
	done    bool
	pct     int
	step    string
	err     string
}

var J = &job{}

func (j *job) set(pct int, step string) {
	j.mu.Lock()
	j.pct, j.step = pct, step
	j.mu.Unlock()
	logf("%d%% %s", pct, step)
}

func main() {
	for _, a := range os.Args[1:] {
		switch strings.ToLower(a) {
		case "--uninstall", "/uninstall":
			uninstallMode = true
		case "/s", "--silent", "/silent":
			silent = true
		}
	}
	if !uninstallMode {
		if err := openPayload(); err != nil {
			msgBox("NF VPN Setup", "فایل نصبی ناقص است؛ لطفاً دوباره دانلود کنید.\n\n"+err.Error())
			os.Exit(2)
		}
	} else {
		version = installedVersion()
	}
	if !isAdmin() {
		msgBox("NF VPN Setup", "برای نصب، روی فایل راست‌کلیک کنید و Run as administrator را بزنید.")
		os.Exit(5)
	}
	if silent {
		var err error
		if uninstallMode {
			err = uninstall(false)
		} else {
			err = install(opts{Desktop: true})
		}
		if err != nil {
			os.Exit(1)
		}
		return
	}
	b := make([]byte, 16)
	_, _ = rand.Read(b)
	token = hex.EncodeToString(b)
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		msgBox("NF VPN Setup", err.Error())
		os.Exit(1)
	}
	port := ln.Addr().(*net.TCPAddr).Port
	go http.Serve(ln, handler(port))
	url := fmt.Sprintf("http://127.0.0.1:%d/?t=%s", port, token)
	if !openWindow(url) {
		openDefault(url)
	}
	watch()
	cleanupWindow()
}

/* ---------------- payload ---------------- */

func openPayload() error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	f, err := os.Open(exe)
	if err != nil {
		return err
	}
	st, _ := f.Stat()
	if st.Size() < 64 {
		return errors.New("too small")
	}
	foot := make([]byte, 32)
	if _, err := f.ReadAt(foot, st.Size()-32); err != nil {
		return err
	}
	if string(foot[:16]) != magic {
		return errors.New("no payload")
	}
	off := int64(binary.LittleEndian.Uint64(foot[16:24]))
	size := int64(binary.LittleEndian.Uint64(foot[24:32]))
	if off <= 0 || size <= 0 || off+size+32 != st.Size() {
		return errors.New("bad payload")
	}
	payloadAt = off
	payload, err = zip.NewReader(io.NewSectionReader(f, off, size), size)
	if err != nil {
		return err
	}
	for _, zf := range payload.File {
		if zf.Name == "app/config.json" {
			rc, err := zf.Open()
			if err == nil {
				var c struct {
					Version string `json:"version"`
				}
				_ = json.NewDecoder(rc).Decode(&c)
				rc.Close()
				if c.Version != "" {
					version = c.Version
				}
			}
		}
	}
	return nil
}

/* ---------------- log ---------------- */

var (
	logMu  sync.Mutex
	logBuf bytes.Buffer
)

func logf(f string, a ...interface{}) {
	logMu.Lock()
	defer logMu.Unlock()
	fmt.Fprintf(&logBuf, time.Now().Format("15:04:05 ")+f+"\n", a...)
}

/* ---------------- page ---------------- */

var (
	hbMu   sync.Mutex
	lastHB time.Time
)

func handler(port int) http.Handler {
	host := fmt.Sprintf("127.0.0.1:%d", port)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Host != host {
			http.Error(w, "forbidden", 403)
			return
		}
		authed := false
		if c, err := r.Cookie("nfs"); err == nil && c.Value == token {
			authed = true
		}
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("X-Content-Type-Options", "nosniff")
		switch r.URL.Path {
		case "/":
			if r.URL.Query().Get("t") != token && !authed {
				http.Error(w, "forbidden", 403)
				return
			}
			http.SetCookie(w, &http.Cookie{Name: "nfs", Value: token, Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode})
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			w.Header().Set("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'")
			w.Write([]byte(pageHTML))
			return
		case "/logo.png":
			w.Header().Set("Content-Type", "image/png")
			w.Write(logoPNG)
			return
		case "/f400.woff", "/f700.woff":
			w.Header().Set("Content-Type", "font/woff")
			if r.URL.Path == "/f400.woff" {
				w.Write(font400)
			} else {
				w.Write(font700)
			}
			return
		}
		if !authed || r.Method != "POST" || r.Header.Get("X-NF") != "1" {
			http.Error(w, "forbidden", 403)
			return
		}
		hbMu.Lock()
		lastHB = time.Now()
		hbMu.Unlock()
		w.Header().Set("Content-Type", "application/json")
		reply := func(v interface{}) { b, _ := json.Marshal(v); w.Write(b) }
		switch r.URL.Path {
		case "/info":
			reply(map[string]interface{}{"mode": map[bool]string{true: "uninstall", false: "install"}[uninstallMode],
				"version": version, "installed": installedVersion(), "dir": installDir(), "os": osName(), "arch": archName()})
		case "/start":
			var o struct {
				Desktop  bool `json:"desktop"`
				Startup  bool `json:"startup"`
				KeepData bool `json:"keepData"`
			}
			_ = json.NewDecoder(io.LimitReader(r.Body, 4096)).Decode(&o)
			J.mu.Lock()
			busy := J.running || J.done
			if !busy {
				J.running = true
			}
			J.mu.Unlock()
			if !busy {
				go func() {
					var err error
					if uninstallMode {
						err = uninstall(o.KeepData)
					} else {
						err = install(opts{Desktop: o.Desktop, Startup: o.Startup})
					}
					J.mu.Lock()
					J.running, J.done = false, true
					if err != nil {
						J.err = err.Error()
						J.done = false
					} else {
						J.pct = 100
					}
					J.mu.Unlock()
				}()
			}
			reply(map[string]bool{"ok": true})
		case "/status":
			J.mu.Lock()
			reply(map[string]interface{}{"running": J.running, "done": J.done, "pct": J.pct, "step": J.step, "error": J.err})
			if J.err != "" && !J.running {
				J.err = ""
			}
			J.mu.Unlock()
		case "/launch":
			launchApp()
			reply(map[string]bool{"ok": true})
		case "/quit":
			reply(map[string]bool{"ok": true})
			go func() { time.Sleep(300 * time.Millisecond); quit <- struct{}{} }()
		case "/log":
			logMu.Lock()
			reply(map[string]string{"log": logBuf.String()})
			logMu.Unlock()
		case "/hb":
			reply(map[string]bool{"ok": true})
		default:
			http.NotFound(w, r)
		}
	})
}

var quit = make(chan struct{}, 1)

// watch returns when the window is closed (no heartbeat) or the page asked to quit - never during the work.
func watch() {
	start := time.Now()
	for {
		select {
		case <-quit:
			waitJob()
			return
		case <-time.After(time.Second):
		}
		hbMu.Lock()
		hb := lastHB
		hbMu.Unlock()
		J.mu.Lock()
		running := J.running
		J.mu.Unlock()
		if running {
			continue
		}
		if hb.IsZero() {
			if time.Since(start) > 3*time.Minute {
				return
			}
			continue
		}
		if time.Since(hb) > 8*time.Second {
			return
		}
	}
}

func waitJob() {
	for {
		J.mu.Lock()
		r := J.running
		J.mu.Unlock()
		if !r {
			return
		}
		time.Sleep(200 * time.Millisecond)
	}
}

type opts struct {
	Desktop bool
	Startup bool
}
