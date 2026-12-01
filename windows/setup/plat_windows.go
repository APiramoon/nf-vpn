//go:build windows

package main

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"
	"golang.org/x/sys/windows/svc"
	"golang.org/x/sys/windows/svc/mgr"
)

const (
	svcName  = "NFVPN"
	regKey   = `SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\NFVPN`
	runKey   = `Software\Microsoft\Windows\CurrentVersion\Run`
	noWindow = 0x08000000
)

var (
	user32           = windows.NewLazySystemDLL("user32.dll")
	pMessageBoxW     = user32.NewProc("MessageBoxW")
	pGetSystemMetric = user32.NewProc("GetSystemMetrics")
)

func msgBox(title, text string) {
	t, _ := windows.UTF16PtrFromString(text)
	c, _ := windows.UTF16PtrFromString(title)
	pMessageBoxW.Call(0, uintptr(unsafe.Pointer(t)), uintptr(unsafe.Pointer(c)), 0x40|0x80000|0x100000)
}

func isAdmin() bool {
	return windows.GetCurrentProcessToken().IsElevated()
}

func installDir() string {
	pf := os.Getenv("ProgramFiles")
	if pf == "" {
		pf = `C:\Program Files`
	}
	return filepath.Join(pf, "NF VPN")
}

func serviceDataDir() string {
	d := os.Getenv("ProgramData")
	if d == "" {
		d = `C:\ProgramData`
	}
	return filepath.Join(d, "NFVPN")
}

func osName() string {
	v := windows.RtlGetVersion()
	switch {
	case v.MajorVersion >= 10 && v.BuildNumber >= 22000:
		return "Windows 11"
	case v.MajorVersion >= 10:
		return "Windows 10"
	case v.MajorVersion == 6 && v.MinorVersion == 3:
		return "Windows 8.1"
	case v.MajorVersion == 6 && v.MinorVersion == 2:
		return "Windows 8"
	case v.MajorVersion == 6 && v.MinorVersion == 1:
		return "Windows 7"
	}
	return fmt.Sprintf("Windows %d.%d", v.MajorVersion, v.MinorVersion)
}

func archName() string {
	if strings.Contains(os.Getenv("PROCESSOR_ARCHITECTURE")+os.Getenv("PROCESSOR_ARCHITEW6432"), "64") {
		return "64-bit"
	}
	return "32-bit"
}

func hidden(name string, args ...string) *exec.Cmd {
	c := exec.Command(name, args...)
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: noWindow}
	return c
}

func sysExe(name string) string {
	return filepath.Join(os.Getenv("SystemRoot"), "System32", name)
}

// secureDir: only SYSTEM / Administrators may change the program (the service runs it as SYSTEM).
func secureDir(dir string) error {
	sd, err := windows.SecurityDescriptorFromString("D:PAI(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;OICI;0x1200a9;;;BU)(A;OICI;0x1200a9;;;AC)")
	if err != nil {
		return err
	}
	dacl, _, err := sd.DACL()
	if err != nil {
		return err
	}
	return windows.SetNamedSecurityInfo(dir, windows.SE_FILE_OBJECT,
		windows.DACL_SECURITY_INFORMATION|windows.PROTECTED_DACL_SECURITY_INFORMATION, nil, nil, dacl, nil)
}

/* ---------------- running copies ---------------- */

// stopApp closes every running NF VPN window and core started from the install folder (of any user).
func stopApp(dir string) {
	prefix := strings.ToLower(filepath.Clean(dir) + `\`)
	for round := 0; round < 3; round++ {
		n := 0
		snap, err := windows.CreateToolhelp32Snapshot(windows.TH32CS_SNAPPROCESS, 0)
		if err != nil {
			return
		}
		var e windows.ProcessEntry32
		e.Size = uint32(unsafe.Sizeof(e))
		for err = windows.Process32First(snap, &e); err == nil; err = windows.Process32Next(snap, &e) {
			if e.ProcessID == windows.GetCurrentProcessId() {
				continue
			}
			h, err := windows.OpenProcess(windows.PROCESS_QUERY_LIMITED_INFORMATION|windows.PROCESS_TERMINATE|windows.SYNCHRONIZE, false, e.ProcessID)
			if err != nil {
				continue
			}
			buf := make([]uint16, windows.MAX_LONG_PATH)
			size := uint32(len(buf))
			if windows.QueryFullProcessImageName(h, 0, &buf[0], &size) == nil {
				p := strings.ToLower(windows.UTF16ToString(buf[:size]))
				if strings.HasPrefix(p, prefix) && !strings.HasSuffix(p, `\`+strings.ToLower(uninstallExe)) {
					if windows.TerminateProcess(h, 1) == nil {
						n++
						windows.WaitForSingleObject(h, 3000)
					}
				}
			}
			windows.CloseHandle(h)
		}
		windows.CloseHandle(snap)
		if n == 0 {
			return
		}
		time.Sleep(300 * time.Millisecond)
	}
}

func runCleanup(dir string) {
	exe := filepath.Join(dir, appExe)
	if _, err := os.Stat(exe); err == nil {
		c := hidden(exe, "--cleanup")
		_ = c.Start()
		done := make(chan error, 1)
		go func() { done <- c.Wait() }()
		select {
		case <-done:
		case <-time.After(5 * time.Second):
			if c.Process != nil {
				c.Process.Kill()
			}
		}
	}
}

/* ---------------- the service ---------------- */

func serviceStop() {
	m, err := mgr.Connect()
	if err != nil {
		return
	}
	defer m.Disconnect()
	s, err := m.OpenService(svcName)
	if err != nil {
		return
	}
	defer s.Close()
	stopService(s)
}

func stopService(s *mgr.Service) {
	st, err := s.Query()
	if err != nil || st.State == svc.Stopped {
		return
	}
	_, _ = s.Control(svc.Stop)
	for i := 0; i < 60; i++ {
		time.Sleep(250 * time.Millisecond)
		if st, err := s.Query(); err != nil || st.State == svc.Stopped {
			return
		}
	}
}

func serviceInstall(exe string) error {
	m, err := mgr.Connect()
	if err != nil {
		return err
	}
	defer m.Disconnect()
	cfg := mgr.Config{
		DisplayName:  "NF VPN Service",
		Description:  "NF VPN: full-system VPN with leak protection (Xray TUN). Started and stopped by the NF VPN window.",
		StartType:    mgr.StartAutomatic,
		ErrorControl: mgr.ErrorNormal,
	}
	s, err := m.OpenService(svcName)
	if err == nil {
		stopService(s)
		c, err2 := s.Config()
		if err2 == nil {
			c.BinaryPathName = `"` + exe + `" --service`
			c.DisplayName, c.Description, c.StartType = cfg.DisplayName, cfg.Description, cfg.StartType
			if err := s.UpdateConfig(c); err != nil {
				s.Close()
				return err
			}
		}
	} else {
		s, err = m.CreateService(svcName, exe, cfg, "--service")
		if err != nil {
			return err
		}
	}
	defer s.Close()
	_ = s.SetRecoveryActions([]mgr.RecoveryAction{
		{Type: mgr.ServiceRestart, Delay: 2 * time.Second},
		{Type: mgr.ServiceRestart, Delay: 5 * time.Second},
		{Type: mgr.ServiceRestart, Delay: 30 * time.Second},
	}, 3600)
	var last error
	for i := 0; i < 3; i++ {
		if last = s.Start(); last == nil {
			break
		}
		time.Sleep(time.Second)
	}
	if last != nil {
		return last
	}
	for i := 0; i < 40; i++ { // wait until it answers
		if _, err := os.Stat(filepath.Join(serviceDataDir(), "ctl.key")); err == nil {
			return nil
		}
		time.Sleep(250 * time.Millisecond)
	}
	return nil
}

func serviceRemove() error {
	m, err := mgr.Connect()
	if err != nil {
		return err
	}
	defer m.Disconnect()
	s, err := m.OpenService(svcName)
	if err != nil {
		return nil
	}
	stopService(s)
	err = s.Delete()
	s.Close()
	return err
}

/* ---------------- shortcuts ---------------- */

func startMenuDir() string {
	return filepath.Join(os.Getenv("ProgramData"), `Microsoft\Windows\Start Menu\Programs`)
}

func publicDesktop() string {
	p := os.Getenv("PUBLIC")
	if p == "" {
		p = `C:\Users\Public`
	}
	return filepath.Join(p, "Desktop")
}

func psq(s string) string { return "'" + strings.ReplaceAll(s, "'", "''") + "'" }

func makeLink(lnk, target, dir, desc string) error {
	script := "$s=(New-Object -ComObject WScript.Shell).CreateShortcut(" + psq(lnk) + ");" +
		"$s.TargetPath=" + psq(target) + ";$s.WorkingDirectory=" + psq(dir) + ";$s.IconLocation=" + psq(target+",0") + ";" +
		"$s.Description=" + psq(desc) + ";$s.Save()"
	out, err := hidden(sysExe(`WindowsPowerShell\v1.0\powershell.exe`), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script).CombinedOutput()
	if err != nil {
		return fmt.Errorf("%v: %s", err, strings.TrimSpace(string(out)))
	}
	return nil
}

func shortcuts(dir string, desktop bool) error {
	exe := filepath.Join(dir, appExe)
	err := makeLink(filepath.Join(startMenuDir(), "NF VPN.lnk"), exe, dir, "NF VPN")
	if desktop {
		if e := makeLink(filepath.Join(publicDesktop(), "NF VPN.lnk"), exe, dir, "NF VPN"); e != nil {
			err = e
		}
	}
	return err
}

func removeShortcuts() {
	os.Remove(filepath.Join(startMenuDir(), "NF VPN.lnk"))
	os.Remove(filepath.Join(publicDesktop(), "NF VPN.lnk"))
	if home, err := os.UserHomeDir(); err == nil {
		os.Remove(filepath.Join(home, "Desktop", "NF VPN.lnk"))
	}
}

func setStartup(exe string, on bool) {
	k, _, err := registry.CreateKey(registry.CURRENT_USER, runKey, registry.SET_VALUE)
	if err != nil {
		return
	}
	defer k.Close()
	if on {
		_ = k.SetStringValue("NF VPN", `"`+exe+`"`)
	} else {
		_ = k.DeleteValue("NF VPN")
	}
}

/* ---------------- "Apps & features" ---------------- */

func registerApp(dir, ver string, size int64) error {
	k, _, err := registry.CreateKey(registry.LOCAL_MACHINE, regKey, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer k.Close()
	un := filepath.Join(dir, uninstallExe)
	for n, v := range map[string]string{
		"DisplayName": "NF VPN", "DisplayVersion": ver, "Publisher": "NUFiLTER", "DisplayIcon": filepath.Join(dir, appExe) + ",0",
		"InstallLocation": dir, "UninstallString": `"` + un + `" --uninstall`, "QuietUninstallString": `"` + un + `" --uninstall /S`,
		"URLInfoAbout": "https://github.com/nufilter/nf-vpn", "HelpLink": "https://t.me/NUFiLTER",
		"InstallDate": time.Now().Format("20060102"),
	} {
		if err := k.SetStringValue(n, v); err != nil {
			return err
		}
	}
	_ = k.SetDWordValue("NoModify", 1)
	_ = k.SetDWordValue("NoRepair", 1)
	_ = k.SetDWordValue("EstimatedSize", uint32(size/1024))
	return nil
}

func unregisterApp() { _ = registry.DeleteKey(registry.LOCAL_MACHINE, regKey) }

func installedVersion() string {
	k, err := registry.OpenKey(registry.LOCAL_MACHINE, regKey, registry.QUERY_VALUE)
	if err != nil {
		return ""
	}
	defer k.Close()
	v, _, _ := k.GetStringValue("DisplayVersion")
	return v
}

func removeUserData() {
	if d := os.Getenv("LOCALAPPDATA"); d != "" {
		_ = os.RemoveAll(filepath.Join(d, "NFVPN"))
	}
}

// scheduleRemove deletes the folder (with this uninstaller in it) a moment after we exit.
func scheduleRemove(dir string) {
	if !strings.HasSuffix(strings.ToLower(dir), `\nf vpn`) { // never anything else
		return
	}
	c := hidden(sysExe("cmd.exe"))
	c.SysProcAttr.CmdLine = `cmd.exe /C ping 127.0.0.1 -n 4 > nul & rmdir /S /Q "` + dir + `"`
	c.Dir = os.TempDir()
	_ = c.Start()
}

func launchApp() {
	exe := filepath.Join(installDir(), appExe)
	// start it as the signed-in user, not elevated: through Explorer
	c := exec.Command(filepath.Join(os.Getenv("SystemRoot"), "explorer.exe"), exe)
	if err := c.Start(); err != nil {
		_ = exec.Command(exe).Start()
	}
}

/* ---------------- the setup window ---------------- */

var webDir string

func findBrowser() string {
	var c []string
	for _, env := range []string{"ProgramFiles(x86)", "ProgramFiles", "ProgramW6432", "LOCALAPPDATA"} {
		if d := os.Getenv(env); d != "" {
			c = append(c, filepath.Join(d, `Microsoft\Edge\Application\msedge.exe`), filepath.Join(d, `Google\Chrome\Application\chrome.exe`))
		}
	}
	for _, p := range c {
		if st, err := os.Stat(p); err == nil && !st.IsDir() {
			return p
		}
	}
	return ""
}

func openWindow(url string) bool {
	b := findBrowser()
	if b == "" {
		return false
	}
	webDir, _ = os.MkdirTemp("", "nfvpn-setup-")
	w, h := 780, 600
	sw, _, _ := pGetSystemMetric.Call(0)
	sh, _, _ := pGetSystemMetric.Call(1)
	x, y := (int(sw)-w)/2, (int(sh)-h)/2
	if x < 0 {
		x = 0
	}
	if y < 0 {
		y = 0
	}
	args := []string{"--app=" + url, "--user-data-dir=" + webDir, fmt.Sprintf("--window-size=%d,%d", w, h),
		fmt.Sprintf("--window-position=%d,%d", x, y), "--no-first-run", "--no-default-browser-check", "--disable-sync",
		"--disable-extensions", "--disable-features=Translate,msEdgeTranslate,msUndersideButton,msHubApps", "--disable-background-mode", "--lang=fa"}
	if err := exec.Command(b, args...).Start(); err != nil {
		return false
	}
	return true
}

func openDefault(url string) {
	_ = exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", url).Start()
}

func cleanupWindow() {
	if webDir != "" {
		time.Sleep(1500 * time.Millisecond)
		os.RemoveAll(webDir)
	}
}
