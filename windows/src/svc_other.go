//go:build !windows

package main

import (
	"os"
	"path/filepath"
)

func svcDataDir() string {
	if d := os.Getenv("NFVPN_SVCDATA"); d != "" {
		return d
	}
	return filepath.Join(os.TempDir(), "nfvpn-svc")
}

func prepareDataDir(dir string) error { _ = os.RemoveAll(dir); return os.MkdirAll(dir, 0o755) }

func writeKey(path, key string) error { return os.WriteFile(path, []byte(key), 0o644) }

func ifaceBytes(name string) (uint64, uint64) { return 0, 0 }

// runService (tests): serves until killed.
func runService() error { return svcServe(make(chan struct{})) }
