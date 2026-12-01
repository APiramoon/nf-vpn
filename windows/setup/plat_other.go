//go:build !windows

package main

// Stand-ins so the setup screens can be tested on Linux.

import (
	"os"
	"os/exec"
	"path/filepath"
	"time"
)

func msgBox(title, text string) { println(title + ": " + text) }
func isAdmin() bool             { return true }
func installDir() string {
	if d := os.Getenv("NFSETUP_DIR"); d != "" {
		return d
	}
	return filepath.Join(os.TempDir(), "NF VPN")
}
func serviceDataDir() string     { return filepath.Join(os.TempDir(), "nfsetup-svcdata") }
func osName() string             { return "Linux (test)" }
func archName() string           { return "64-bit" }
func secureDir(dir string) error { return nil }
func stopApp(dir string)         { time.Sleep(200 * time.Millisecond) }
func runCleanup(dir string)      {}
func serviceStop()               {}
func serviceInstall(exe string) error {
	time.Sleep(600 * time.Millisecond)
	logf("service -> %s", exe)
	return nil
}
func serviceRemove() error                     { time.Sleep(400 * time.Millisecond); return nil }
func shortcuts(dir string, desktop bool) error { logf("shortcuts desktop=%v", desktop); return nil }
func removeShortcuts()                         {}
func setStartup(exe string, on bool)           {}
func registerApp(dir, ver string, size int64) error {
	return os.WriteFile(filepath.Join(os.TempDir(), "nfsetup-reg"), []byte(ver), 0o644)
}
func unregisterApp() { os.Remove(filepath.Join(os.TempDir(), "nfsetup-reg")) }
func installedVersion() string {
	b, _ := os.ReadFile(filepath.Join(os.TempDir(), "nfsetup-reg"))
	return string(b)
}
func removeUserData()           {}
func scheduleRemove(dir string) {}
func launchApp()                { logf("launch") }
func openWindow(url string) bool {
	if f := os.Getenv("NFSETUP_URLFILE"); f != "" {
		os.WriteFile(f, []byte(url), 0o644)
		return true
	}
	return false
}
func openDefault(url string) { _ = exec.Command("true").Run() }
func cleanupWindow()         {}
