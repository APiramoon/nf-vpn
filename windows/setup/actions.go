package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const (
	appExe       = "NF VPN.exe"
	uninstallExe = "Uninstall NF VPN.exe"
)

// safeJoin keeps every payload file inside the install folder.
func safeJoin(dir, name string) (string, error) {
	name = filepath.FromSlash(name)
	if name == "" || filepath.IsAbs(name) || strings.Contains(name, ":") {
		return "", fmt.Errorf("bad name %q", name)
	}
	p := filepath.Join(dir, name)
	rel, err := filepath.Rel(dir, p)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return "", fmt.Errorf("bad name %q", name)
	}
	return p, nil
}

func writeFile(dst string, r io.Reader) error {
	if err := os.MkdirAll(filepath.Dir(dst), 0o755); err != nil {
		return err
	}
	tmp := dst + ".new"
	f, err := os.Create(tmp)
	if err != nil {
		return err
	}
	if _, err := io.Copy(f, r); err != nil {
		f.Close()
		os.Remove(tmp)
		return err
	}
	if err := f.Close(); err != nil {
		os.Remove(tmp)
		return err
	}
	var last error
	for i := 0; i < 25; i++ { // a file still held by a closing program
		_ = os.Remove(dst)
		if last = os.Rename(tmp, dst); last == nil {
			return nil
		}
		time.Sleep(200 * time.Millisecond)
	}
	os.Remove(tmp)
	return fmt.Errorf("%s: %v", filepath.Base(dst), last)
}

func install(o opts) error {
	if payload == nil {
		return errors.New("no payload")
	}
	dir := installDir()
	J.set(4, "آماده‌سازی…")
	J.set(8, "بستن نسخه‌ی قبلی…")
	serviceStop() // first: killing its process would make Windows restart it
	stopApp(dir)
	J.set(14, "ساخت پوشه‌ی برنامه…")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return fmt.Errorf("پوشه ساخته نشد: %v", err)
	}
	if err := secureDir(dir); err != nil {
		logf("acl: %v", err)
	}
	var total, done int64
	for _, f := range payload.File {
		total += int64(f.UncompressedSize64)
	}
	if total == 0 {
		total = 1
	}
	for _, f := range payload.File {
		if strings.HasSuffix(f.Name, "/") {
			continue
		}
		dst, err := safeJoin(dir, f.Name)
		if err != nil {
			return err
		}
		rc, err := f.Open()
		if err != nil {
			return err
		}
		err = writeFile(dst, rc)
		rc.Close()
		if err != nil {
			return fmt.Errorf("کپی فایل‌ها: %v", err)
		}
		done += int64(f.UncompressedSize64)
		J.set(15+int(60*done/total), "کپی فایل‌ها… "+filepath.Base(f.Name))
	}
	J.set(77, "ساخت برنامه‌ی حذف…")
	if err := copySelf(filepath.Join(dir, uninstallExe)); err != nil {
		return err
	}
	J.set(83, "نصب سرویس اتصال (ضد نشت)…")
	if err := serviceInstall(filepath.Join(dir, appExe)); err != nil {
		return fmt.Errorf("سرویس نصب نشد: %v", err)
	}
	J.set(91, "ساخت میانبرها…")
	if err := shortcuts(dir, o.Desktop); err != nil {
		logf("shortcuts: %v", err)
	}
	if o.Startup {
		setStartup(filepath.Join(dir, appExe), true)
	}
	J.set(96, "ثبت در ویندوز…")
	if err := registerApp(dir, version, dirSize(dir)); err != nil {
		logf("register: %v", err)
	}
	J.set(100, "نصب تمام شد")
	return nil
}

func copySelf(dst string) error {
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	f, err := os.Open(exe)
	if err != nil {
		return err
	}
	defer f.Close()
	var r io.Reader = f
	if payloadAt > 0 {
		r = io.LimitReader(f, payloadAt)
	}
	if same(exe, dst) {
		return nil
	}
	return writeFile(dst, r)
}

func same(a, b string) bool {
	x, err1 := os.Stat(a)
	y, err2 := os.Stat(b)
	return err1 == nil && err2 == nil && os.SameFile(x, y)
}

func dirSize(dir string) int64 {
	var n int64
	filepath.Walk(dir, func(_ string, fi os.FileInfo, err error) error {
		if err == nil && !fi.IsDir() {
			n += fi.Size()
		}
		return nil
	})
	return n
}

func uninstall(keep bool) error {
	dir := installDir()
	J.set(6, "قطع اتصال و حذف سرویس…")
	if err := serviceRemove(); err != nil {
		logf("service: %v", err)
	}
	J.set(25, "بستن برنامه…")
	runCleanup(dir)
	stopApp(dir)
	J.set(45, "حذف میانبرها…")
	removeShortcuts()
	setStartup("", false)
	unregisterApp()
	J.set(62, "حذف فایل‌ها…")
	self, _ := os.Executable()
	entries, _ := os.ReadDir(dir)
	for _, e := range entries {
		p := filepath.Join(dir, e.Name())
		if same(p, self) {
			continue
		}
		for i := 0; i < 10; i++ {
			if os.RemoveAll(p) == nil {
				break
			}
			time.Sleep(300 * time.Millisecond)
		}
	}
	_ = os.RemoveAll(serviceDataDir())
	if !keep {
		J.set(80, "پاک کردن تنظیمات…")
		removeUserData()
	}
	J.set(92, "پایان…")
	scheduleRemove(dir)
	J.set(100, "حذف شد")
	return nil
}
