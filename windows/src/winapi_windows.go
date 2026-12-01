//go:build windows

package main

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

const xrayExe = "xray.exe"

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")
	advapi32 = syscall.NewLazyDLL("advapi32.dll")
	wininet  = syscall.NewLazyDLL("wininet.dll")

	pMessageBoxW      = user32.NewProc("MessageBoxW")
	pOpenClipboard    = user32.NewProc("OpenClipboard")
	pCloseClipboard   = user32.NewProc("CloseClipboard")
	pEmptyClipboard   = user32.NewProc("EmptyClipboard")
	pGetClipboardData = user32.NewProc("GetClipboardData")
	pSetClipboardData = user32.NewProc("SetClipboardData")
	pGlobalAlloc      = kernel32.NewProc("GlobalAlloc")
	pGlobalFree       = kernel32.NewProc("GlobalFree")
	pGlobalLock       = kernel32.NewProc("GlobalLock")
	pGlobalUnlock     = kernel32.NewProc("GlobalUnlock")
	pCreateJobObjectW = kernel32.NewProc("CreateJobObjectW")
	pSetInfoJob       = kernel32.NewProc("SetInformationJobObject")
	pAssignJob        = kernel32.NewProc("AssignProcessToJobObject")
	pRegSetValueExW   = advapi32.NewProc("RegSetValueExW")
	pRegDeleteValueW  = advapi32.NewProc("RegDeleteValueW")
	pRegCreateKeyExW  = advapi32.NewProc("RegCreateKeyExW")
	pInetSetOption    = wininet.NewProc("InternetSetOptionW")
	pInetQueryOption  = wininet.NewProc("InternetQueryOptionW")
)

func u16(s string) *uint16 {
	p, _ := syscall.UTF16PtrFromString(strings.ReplaceAll(s, "\x00", ""))
	return p
}

func wstr(p uintptr) string {
	if p == 0 {
		return ""
	}
	var out []uint16
	for i := uintptr(0); i < 32768; i++ {
		c := *(*uint16)(unsafe.Pointer(p + i*2))
		if c == 0 {
			break
		}
		out = append(out, c)
	}
	return syscall.UTF16ToString(out)
}

func userDataDir() string {
	d := os.Getenv("LOCALAPPDATA")
	if d == "" {
		d, _ = os.UserCacheDir()
	}
	return filepath.Join(d, "NFVPN")
}

func msgBox(title, text string) {
	// MB_OK | MB_ICONINFORMATION | MB_RIGHT | MB_RTLREADING
	pMessageBoxW.Call(0, uintptr(unsafe.Pointer(u16(text))), uintptr(unsafe.Pointer(u16(title))), 0x40|0x80000|0x100000)
}

/* ---------------- processes ---------------- */

var job uintptr

func init() {
	// every Xray we start dies with us, even if this program is killed (no stray core keeping the ports busy)
	j, _, _ := pCreateJobObjectW.Call(0, 0)
	if j == 0 {
		return
	}
	var info [144]byte                             // JOBOBJECT_EXTENDED_LIMIT_INFORMATION
	*(*uint32)(unsafe.Pointer(&info[16])) = 0x2000 // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
	if r, _, _ := pSetInfoJob.Call(j, 9, uintptr(unsafe.Pointer(&info[0])), uintptr(len(info))); r != 0 {
		job = j
	}
}

func hideWindow(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} // CREATE_NO_WINDOW
}

func afterStart(cmd *exec.Cmd) {
	if job == 0 || cmd.Process == nil {
		return
	}
	h, err := syscall.OpenProcess(0x0100|0x0001, false, uint32(cmd.Process.Pid)) // SET_QUOTA | TERMINATE
	if err != nil {
		return
	}
	pAssignJob.Call(job, uintptr(h))
	syscall.CloseHandle(h)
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

func findBrowser() string {
	var c []string
	for _, env := range []string{"ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"} {
		if d := os.Getenv(env); d != "" {
			c = append(c, filepath.Join(d, `Microsoft\Edge\Application\msedge.exe`))
		}
	}
	for _, env := range []string{"ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"} {
		if d := os.Getenv(env); d != "" {
			c = append(c, filepath.Join(d, `Google\Chrome\Application\chrome.exe`))
		}
	}
	for _, p := range c {
		if st, err := os.Stat(p); err == nil && !st.IsDir() {
			return p
		}
	}
	return ""
}

func openURL(u string) {
	l := strings.ToLower(u)
	if !(strings.HasPrefix(l, "http://") || strings.HasPrefix(l, "https://") || strings.HasPrefix(l, "tg://") || strings.HasPrefix(l, "mailto:")) {
		return
	}
	cmd := exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", u)
	_ = cmd.Start()
	go cmd.Wait()
}

/* ---------------- registry ---------------- */

const (
	hkcu = uintptr(0x80000001)
	hklm = syscall.HKEY_LOCAL_MACHINE
)

func machineID() string {
	var k syscall.Handle
	if syscall.RegOpenKeyEx(hklm, u16(`SOFTWARE\Microsoft\Cryptography`), 0, syscall.KEY_READ|0x0100, &k) != nil {
		return ""
	}
	defer syscall.RegCloseKey(k)
	buf := make([]uint16, 128)
	n := uint32(len(buf) * 2)
	var typ uint32
	if syscall.RegQueryValueEx(k, u16("MachineGuid"), nil, &typ, (*byte)(unsafe.Pointer(&buf[0])), &n) != nil {
		return ""
	}
	return syscall.UTF16ToString(buf)
}

func regSetString(root uintptr, path, name, val string) {
	var k syscall.Handle
	r, _, _ := pRegCreateKeyExW.Call(root, uintptr(unsafe.Pointer(u16(path))), 0, 0, 0, uintptr(syscall.KEY_SET_VALUE), 0, uintptr(unsafe.Pointer(&k)), 0)
	if r != 0 {
		return
	}
	defer syscall.RegCloseKey(k)
	v, _ := syscall.UTF16FromString(val)
	pRegSetValueExW.Call(uintptr(k), uintptr(unsafe.Pointer(u16(name))), 0, syscall.REG_SZ, uintptr(unsafe.Pointer(&v[0])), uintptr(len(v)*2))
}

func regDelete(root uintptr, path, name string) {
	var k syscall.Handle
	if syscall.RegOpenKeyEx(syscall.Handle(root), u16(path), 0, syscall.KEY_SET_VALUE, &k) != nil {
		return
	}
	defer syscall.RegCloseKey(k)
	pRegDeleteValueW.Call(uintptr(k), uintptr(unsafe.Pointer(u16(name))))
}

/* ---------------- clipboard ---------------- */

func openClip() bool {
	for i := 0; i < 10; i++ {
		if r, _, _ := pOpenClipboard.Call(0); r != 0 {
			return true
		}
		time.Sleep(30 * time.Millisecond)
	}
	return false
}

func setClip(s string) {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if !openClip() {
		return
	}
	defer pCloseClipboard.Call()
	pEmptyClipboard.Call()
	v, _ := syscall.UTF16FromString(strings.ReplaceAll(s, "\x00", ""))
	h, _, _ := pGlobalAlloc.Call(0x0002, uintptr(len(v)*2)) // GMEM_MOVEABLE
	if h == 0 {
		return
	}
	p, _, _ := pGlobalLock.Call(h)
	if p == 0 {
		pGlobalFree.Call(h)
		return
	}
	copy(unsafe.Slice((*uint16)(unsafe.Pointer(p)), len(v)), v)
	pGlobalUnlock.Call(h)
	if r, _, _ := pSetClipboardData.Call(13, h); r == 0 { // CF_UNICODETEXT
		pGlobalFree.Call(h)
	}
}

func getClip() string {
	runtime.LockOSThread()
	defer runtime.UnlockOSThread()
	if !openClip() {
		return ""
	}
	defer pCloseClipboard.Call()
	h, _, _ := pGetClipboardData.Call(13)
	if h == 0 {
		return ""
	}
	p, _, _ := pGlobalLock.Call(h)
	if p == 0 {
		return ""
	}
	defer pGlobalUnlock.Call(h)
	return wstr(p)
}

/* ---------------- Windows' system proxy (the "LAN settings" every browser uses) ---------------- */

type proxyConf struct {
	Flags  uint32 `json:"flags"`
	Server string `json:"server"`
	Bypass string `json:"bypass"`
	PAC    string `json:"pac"`
}

const ourBypass = "localhost;127.*;10.*;172.16.*;172.17.*;172.18.*;172.19.*;172.20.*;172.21.*;172.22.*;172.23.*;172.24.*;172.25.*;172.26.*;172.27.*;172.28.*;172.29.*;172.30.*;172.31.*;192.168.*;<local>"

func proxyGet() (proxyConf, bool) {
	opts := []perConnOpt{{Option: 1}, {Option: 2}, {Option: 3}, {Option: 4}}
	l := perConnList{Count: uint32(len(opts)), Opts: uintptr(unsafe.Pointer(&opts[0]))}
	l.Size = uint32(unsafe.Sizeof(l))
	size := l.Size
	r, _, _ := pInetQueryOption.Call(0, 75, uintptr(unsafe.Pointer(&l)), uintptr(unsafe.Pointer(&size)))
	runtime.KeepAlive(opts)
	if r == 0 {
		return proxyConf{}, false
	}
	c := proxyConf{Flags: uint32(opts[0].Value)}
	for i, dst := range []*string{&c.Server, &c.Bypass, &c.PAC} {
		if p := opts[i+1].Value; p != 0 {
			*dst = wstr(p)
			pGlobalFree.Call(p)
		}
	}
	return c, true
}

func proxySet(c proxyConf) error {
	sp, bp, pp := u16(c.Server), u16(c.Bypass), u16(c.PAC)
	opts := []perConnOpt{
		{Option: 1, Value: uintptr(c.Flags)},
		{Option: 2, Value: uintptr(unsafe.Pointer(sp))},
		{Option: 3, Value: uintptr(unsafe.Pointer(bp))},
		{Option: 4, Value: uintptr(unsafe.Pointer(pp))},
	}
	l := perConnList{Count: uint32(len(opts)), Opts: uintptr(unsafe.Pointer(&opts[0]))}
	l.Size = uint32(unsafe.Sizeof(l))
	r, _, e := pInetSetOption.Call(0, 75, uintptr(unsafe.Pointer(&l)), uintptr(l.Size))
	runtime.KeepAlive(opts)
	runtime.KeepAlive(sp)
	runtime.KeepAlive(bp)
	runtime.KeepAlive(pp)
	pInetSetOption.Call(0, 39, 0, 0) // SETTINGS_CHANGED
	pInetSetOption.Call(0, 37, 0, 0) // REFRESH
	if r == 0 {
		return e
	}
	return nil
}

const runOnce = `Software\Microsoft\Windows\CurrentVersion\RunOnce`

func isOurs(server string) bool {
	if a := pref("proxy_addr"); a != "" && server == a {
		return true
	}
	return strings.Contains(server, "127.0.0.1:10810")
}

func proxyOn(server string) error {
	if cur, ok := proxyGet(); ok && !isOurs(cur.Server) && pref("proxy_on") != "1" {
		b, _ := json.Marshal(cur) // the user's own setting, put back on disconnect
		setPref("proxy_prev", string(b))
	}
	setPref("proxy_on", "1")
	setPref("proxy_addr", server)
	exe, _ := os.Executable()
	regSetString(hkcu, runOnce, "NFVPNCleanup", `"`+exe+`" --cleanup`) // if Windows shuts down while connected
	err := proxySet(proxyConf{Flags: 1 | 2, Server: server, Bypass: ourBypass})
	if err == nil {
		logf("system proxy on: %s", server)
	}
	return err
}

func proxyRestore() {
	cur, ok := proxyGet()
	if pref("proxy_on") != "1" && !(ok && isOurs(cur.Server) && cur.Flags&2 != 0) {
		return
	}
	prev := proxyConf{Flags: 1 | 8}
	if s := pref("proxy_prev"); s != "" {
		var p proxyConf
		if json.Unmarshal([]byte(s), &p) == nil && !isOurs(p.Server) && p.Flags != 0 {
			prev = p
		}
	}
	if err := proxySet(prev); err != nil {
		logf("system proxy restore: %v", err)
	} else {
		logf("system proxy off")
	}
	setPref("proxy_on", "")
	regDelete(hkcu, runOnce, "NFVPNCleanup")
}

func proxyRecover() { proxyRestore() }

/* ---------------- start with Windows ---------------- */

const runKey = `Software\Microsoft\Windows\CurrentVersion\Run`

func startupOn() bool {
	var k syscall.Handle
	if syscall.RegOpenKeyEx(syscall.Handle(hkcu), u16(runKey), 0, syscall.KEY_READ, &k) != nil {
		return false
	}
	defer syscall.RegCloseKey(k)
	var typ, n uint32
	return syscall.RegQueryValueEx(k, u16("NF VPN"), nil, &typ, nil, &n) == nil
}

func setStartup(on bool) {
	if on {
		exe, _ := os.Executable()
		regSetString(hkcu, runKey, "NF VPN", `"`+exe+`"`)
	} else {
		regDelete(hkcu, runKey, "NF VPN")
	}
}
