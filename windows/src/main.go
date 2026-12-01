// NF VPN for Windows.
//
// The same interface as the Android app (app/index.html) runs in a small Edge "app" window. This program is the
// "bridge" behind it: it talks to our server, runs the Xray core (core/xray.exe) and points Windows' system proxy at
// it. Only the Go standard library is used.
//
// Folder layout (made by the bot, see winbuild.py):
//
//	NF VPN.exe
//	app/  index.html config.json server.pem extra_roots.pem logo.png fonts/
//	core/ xray.exe geoip.dat geosite.dat
package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
)

// uiPort is fixed, so the page keeps its saved settings (localStorage is per address). If Windows has reserved it,
// another one is used and remembered.
var uiPort = 47613

var (
	exeDir, appDir, coreDir, dataDir string
	cfgJSON                          string
	srvHost                          string
	srvBase                          string
	token                            string
)

func main() {
	exe, _ := os.Executable()
	exeDir = filepath.Dir(exe)
	if h := os.Getenv("NFVPN_HOME"); h != "" {
		exeDir = h
	}
	appDir = filepath.Join(exeDir, "app")
	coreDir = filepath.Join(exeDir, "core")
	dataDir = userDataDir()
	_ = os.MkdirAll(dataDir, 0o755)
	loadPrefs()

	for _, a := range os.Args[1:] {
		if a == "--service" { // started by Windows as the "NF VPN" service
			if err := runService(); err != nil {
				logf("service: %v", err)
				os.Exit(1)
			}
			return
		}
		if a == "--cleanup" { // runs once at the next sign-in if Windows was shut down while connected
			proxyRestore()
			return
		}
	}

	ports := []int{47613}
	if p, _ := strconv.Atoi(pref("ui_port")); p > 0 && p != 47613 {
		ports = []int{p, 47613}
	}
	for _, p := range ports { // already running: just bring up its window
		c := http.Client{Timeout: 1200 * time.Millisecond}
		if r, e := c.Get(fmt.Sprintf("http://127.0.0.1:%d/__nf/show", p)); e == nil {
			b, _ := io.ReadAll(io.LimitReader(r.Body, 16))
			r.Body.Close()
			if string(b) == "ok" {
				return
			}
		}
	}
	ports = append(ports, 47623, 38613, 28613, 51613, 0)
	var ln net.Listener
	var err error
	for _, p := range ports {
		if ln, err = net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", p)); err == nil {
			uiPort = ln.Addr().(*net.TCPAddr).Port
			break
		}
	}
	if err != nil {
		msgBox("NF VPN", "برنامه نتونست شروع بشه:\n"+err.Error())
		return
	}
	if uiPort != 47613 {
		setPref("ui_port", strconv.Itoa(uiPort))
	}
	if err := loadConfig(); err != nil {
		msgBox("NF VPN", "فایل‌های برنامه ناقص است؛ لطفاً فایل zip را کامل از حالت فشرده خارج کنید.\n\n"+err.Error())
		return
	}
	token = randHex(16)
	logf("NF VPN for Windows started, %s (ui port %d)", srvHost, uiPort)
	proxyRecover() // the proxy was left on by a crash / power cut -> internet would be broken
	go func() { _ = http.Serve(ln, handler()) }()
	go relayServe()
	adoptService()
	openWindow(false)
	watch()
	shutdown()
}

func shutdown() {
	logf("window closed, exiting")
	disconnect()
	time.Sleep(200 * time.Millisecond)
	os.Exit(0)
}

func loadConfig() error {
	b, err := os.ReadFile(filepath.Join(appDir, "config.json"))
	if err != nil {
		return err
	}
	var c map[string]interface{}
	if err := json.Unmarshal(b, &c); err != nil {
		return err
	}
	host, _ := c["host"].(string)
	port, _ := c["port"].(float64)
	if host == "" {
		return fmt.Errorf("config.json: host")
	}
	if port == 0 {
		port = 443
	}
	srvHost = host
	srvBase = fmt.Sprintf("https://%s:%d", host, int(port))
	c["platform"] = "windows"
	nb, _ := json.Marshal(c)
	cfgJSON = string(nb)
	return initTLS()
}

func randHex(n int) string {
	b := make([]byte, n)
	_, _ = rand.Read(b)
	return hex.EncodeToString(b)
}

/* ---------------- preferences (a small json file) ---------------- */

var (
	prefMu sync.Mutex
	prefs  = map[string]string{}
)

func loadPrefs() {
	b, err := os.ReadFile(filepath.Join(dataDir, "prefs.json"))
	if err == nil {
		_ = json.Unmarshal(b, &prefs)
	}
}

func pref(k string) string {
	prefMu.Lock()
	defer prefMu.Unlock()
	return prefs[k]
}

func setPref(k, v string) {
	prefMu.Lock()
	prefs[k] = v
	b, _ := json.MarshalIndent(prefs, "", " ")
	prefMu.Unlock()
	tmp := filepath.Join(dataDir, "prefs.json.tmp")
	if os.WriteFile(tmp, b, 0o600) == nil {
		_ = os.Rename(tmp, filepath.Join(dataDir, "prefs.json"))
	}
}

/* ---------------- log (shown in the app's "connection log") ---------------- */

var (
	logMu  sync.Mutex
	logBuf strings.Builder
)

func logf(f string, a ...interface{}) {
	s := fmt.Sprintf(f, a...)
	logMu.Lock()
	defer logMu.Unlock()
	logBuf.WriteString(time.Now().Format("15:04:05") + "  " + s + "\n")
	if logBuf.Len() > 12000 {
		t := logBuf.String()
		t = t[len(t)-9000:]
		if i := strings.IndexByte(t, '\n'); i >= 0 {
			t = t[i+1:]
		}
		logBuf.Reset()
		logBuf.WriteString(t)
	}
}

func logText() string {
	logMu.Lock()
	defer logMu.Unlock()
	return logBuf.String()
}

/* ---------------- the window ---------------- */

var (
	winMu     sync.Mutex
	lastOpen  time.Time
	usedPlain bool
	browser   chan struct{} // closed when the app window's browser process ends
	browserAt time.Time
)

// browserRunning: the Edge/Chrome we started is still open. (If it handed over to an already running one and
// exited at once, we can't tell -> treat it as open.)
func browserRunning() bool {
	winMu.Lock()
	b := browser
	winMu.Unlock()
	if b == nil {
		return false
	}
	select {
	case <-b:
		return false
	default:
		return true
	}
}

func pageURL() string {
	return fmt.Sprintf("http://127.0.0.1:%d/?t=%s", uiPort, token)
}

// openWindow shows the interface: an Edge (or Chrome) "app" window, or the default browser if neither is found.
func openWindow(plain bool) {
	winMu.Lock()
	if time.Since(lastOpen) < 2*time.Second {
		winMu.Unlock()
		return
	}
	lastOpen = time.Now()
	winMu.Unlock()
	if !plain {
		if b := findBrowser(); b != "" {
			args := []string{"--app=" + pageURL(), "--user-data-dir=" + filepath.Join(dataDir, "web"),
				"--window-size=440,900", "--no-first-run", "--no-default-browser-check", "--disable-sync",
				"--disable-features=Translate,msEdgeTranslate,msUndersideButton,msHubApps",
				"--disable-background-mode", "--lang=fa"}
			if done, err := startHidden(b, args...); err == nil {
				logf("window: %s", filepath.Base(b))
				t0 := time.Now()
				quick := make(chan struct{}) // stays open if the browser handed over to a running one
				go func() {
					<-done
					if time.Since(t0) > 4*time.Second {
						close(quick)
					}
				}()
				winMu.Lock()
				browser, browserAt = quick, t0
				winMu.Unlock()
				return
			} else {
				logf("window %s: %v", b, err)
			}
		}
	}
	usedPlain = true
	logf("window: default browser")
	openURL(pageURL())
}

// watch returns when the window has been closed (no page connected for a while).
func watch() {
	start := time.Now()
	triedPlain := false
	var last time.Time
	for {
		time.Sleep(time.Second)
		n := hub.count()
		if n > 0 {
			last = time.Now()
			continue
		}
		if last.IsZero() {
			if !triedPlain && time.Since(start) > 25*time.Second {
				triedPlain = true
				openWindow(true) // the app window didn't come up
			}
			if time.Since(start) > 4*time.Minute {
				return
			}
			continue
		}
		// closed: no page for 12 s and the window's browser has ended (or nothing at all for 3 minutes)
		if gone := time.Since(last); (gone > 12*time.Second && !browserRunning()) || gone > 3*time.Minute {
			return
		}
	}
}
