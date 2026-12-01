//go:build !windows

package main

// Stand-ins so the program can be built and tested on Linux (the real versions are in winapi_windows.go).

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
)

const xrayExe = "xray"

func userDataDir() string {
	if d := os.Getenv("NFVPN_DATA"); d != "" {
		return d
	}
	d, _ := os.UserCacheDir()
	return filepath.Join(d, "NFVPN")
}

func msgBox(title, text string) { println(title + ": " + text) }
func hideWindow(cmd *exec.Cmd)  {}
func afterStart(cmd *exec.Cmd)  {}
func findBrowser() string       { return os.Getenv("NFVPN_BROWSER") }
func openURL(u string)          { logf("open url: %s", u); appendTest("open " + u) }
func machineID() string {
	b, _ := os.ReadFile("/etc/machine-id")
	return strings.TrimSpace(string(b))
}

func startHidden(path string, args ...string) (chan struct{}, error) {
	cmd := exec.Command(path, args...)
	if err := cmd.Start(); err != nil {
		return nil, err
	}
	done := make(chan struct{})
	go func() { cmd.Wait(); close(done) }()
	return done, nil
}

var (
	clipMu sync.Mutex
	clip   string
)

func setClip(s string) { clipMu.Lock(); clip = s; clipMu.Unlock(); appendTest("clip " + s) }
func getClip() string  { clipMu.Lock(); defer clipMu.Unlock(); return clip }

func proxyOn(server string) error {
	setPref("proxy_on", "1")
	appendTest("proxy on " + server)
	return nil
}
func proxyRestore() {
	if pref("proxy_on") == "1" {
		setPref("proxy_on", "")
		appendTest("proxy off")
	}
}
func proxyRecover() { proxyRestore() }

func appendTest(s string) {
	if f := os.Getenv("NFVPN_TESTLOG"); f != "" {
		fh, err := os.OpenFile(f, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
		if err == nil {
			fh.WriteString(s + "\n")
			fh.Close()
		}
	}
}

var startup bool

func startupOn() bool    { return startup }
func setStartup(on bool) { startup = on }
