package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/url"
	"runtime"
	"strings"
	"sync"
	"sync/atomic"
)

// bridge = Android's window.AppBridge. Methods with a result return it; the rest answer later through js(...).
func bridge(m string, a []json.RawMessage) string {
	s := func(i int) string {
		if i >= len(a) {
			return ""
		}
		var v string
		if json.Unmarshal(a[i], &v) != nil {
			return strings.Trim(string(a[i]), `"`)
		}
		return v
	}
	n := func(i int) int {
		if i >= len(a) {
			return 0
		}
		var v float64
		_ = json.Unmarshal(a[i], &v)
		return int(v)
	}
	switch m {
	case "getConfig":
		return cfgJSON
	case "getDevice":
		return deviceID()
	case "getLegacyDevice":
		return ""
	case "getTraffic":
		return traffic()
	case "getState":
		return getState()
	case "getLog":
		t := logText()
		if atomic.LoadInt32(&svcActive) == 1 {
			if c := service(); c != nil {
				if r, err := c.call("GET", "/log", nil); err == nil {
					l, _ := r["log"].(string)
					t += "\n----- service -----\n" + l
				}
			}
		}
		return t
	case "log":
		logf("%s", trim(s(0), 400))
	case "pingConfig":
		pingConfig(s(0), s(1), s(2), n(3))
	case "tcpPing":
		tcpPing(s(0), s(1), n(2))
	case "request":
		apiRequest(s(0), s(1), s(2), s(3))
	case "loadImg":
		loadImg(s(0), s(1))
	case "scanStart":
		scanStart(s(0))
	case "scanStop":
		scanStop()
	case "ispInfo":
		ispInfo(s(0))
	case "fetchSub":
		fetchSub(s(0), s(1))
	case "connect":
		connect(s(0), s(1))
	case "disconnect":
		disconnect()
	case "openUrl":
		openURL(winLink(s(0)))
	case "update":
		p := s(0)
		if strings.HasPrefix(p, "http") {
			openURL(p)
		} else {
			openURL(srvBase + winDownload())
		}
	case "copy":
		setClip(s(0))
	case "share": // no share sheet on Windows: copy the text
		setClip(s(0))
		js(`try{toast(T("کپی شد ✅"))}catch(e){}`)
	case "getClip":
		return getClip()
	case "setServers":
		setPref("servers", s(0))
	case "curServer":
		return curName
	case "setLang":
		setPref("lang", s(0))
	case "getBypass":
		return pref("bypass")
	case "setBypass":
		setPref("bypass", s(0))
	case "getIps":
		return localIPs()
	case "listApps":
		js(`window.__apps && window.__apps("[]")`)
	case "makeShortcut":
		return "unsupported"
	case "winGet":
		return winGet()
	case "winSet":
		return winSet(s(0), s(1))
	case "leakTest":
		leakTest(s(0))
	case "ipNow":
		go publicIP()
	case "setBars":
	default:
		logf("bridge: unknown %s", m)
	}
	return ""
}

// winLink: our server's app download link -> the Windows download.
func winLink(raw string) string {
	u, err := url.Parse(raw)
	if err == nil && strings.EqualFold(u.Hostname(), srvHost) && strings.TrimSuffix(u.Path, "/") == "/download" {
		u.Path = winDownload()
		return u.String()
	}
	return raw
}

// winDownload: the setup for this build (the 32-bit one is the Windows 7/8 build).
func winDownload() string {
	if runtime.GOARCH == "386" {
		return "/download/windows7"
	}
	return "/download/windows"
}

/* ---------------- the id the free quota is tied to ---------------- */

var (
	devOnce sync.Once
	devID   string
)

// deviceID: from Windows' own MachineGuid, so deleting the program's data or reinstalling keeps the same id
// (like ANDROID_ID on phones). Starts with "h" like the phone ids.
func deviceID() string {
	devOnce.Do(func() {
		if g := machineID(); len(g) >= 8 {
			h := sha256.Sum256([]byte("NFVPN:" + strings.ToLower(g) + ":windows"))
			devID = "h" + hex.EncodeToString(h[:20])
			return
		}
		if d := pref("device_h"); d != "" {
			devID = d
			return
		}
		devID = "hr" + randHex(16)
		setPref("device_h", devID)
	})
	return devID
}
