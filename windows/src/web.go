package main

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

//go:embed shim.js
var shimJS string

//go:embed winui.js
var winUIJS string

/* ---------------- page -> program messages travel back over one EventSource ---------------- */

type hubT struct {
	mu      sync.Mutex
	clients map[chan string]bool
	queue   []string
}

var hub = &hubT{clients: map[chan string]bool{}}

func (h *hubT) count() int {
	h.mu.Lock()
	defer h.mu.Unlock()
	return len(h.clients)
}

// js runs a piece of javascript in the page (like WebView.evaluateJavascript on Android).
func js(code string) {
	hub.mu.Lock()
	defer hub.mu.Unlock()
	if len(hub.clients) == 0 { // page is (re)loading: deliver when it's back
		hub.queue = append(hub.queue, code)
		if len(hub.queue) > 300 {
			hub.queue = hub.queue[len(hub.queue)-300:]
		}
		return
	}
	for c := range hub.clients {
		select {
		case c <- code:
		default:
		}
	}
}

func q(s string) string { // a javascript string literal
	b, _ := json.Marshal(s)
	return string(b)
}

func serveEvents(w http.ResponseWriter, r *http.Request) {
	fl, ok := w.(http.Flusher)
	if !ok {
		http.Error(w, "no stream", 500)
		return
	}
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	ch := make(chan string, 512)
	hub.mu.Lock()
	hub.clients[ch] = true
	for _, c := range hub.queue {
		ch <- c
	}
	hub.queue = nil
	hub.mu.Unlock()
	defer func() {
		hub.mu.Lock()
		delete(hub.clients, ch)
		hub.mu.Unlock()
	}()
	fmt.Fprint(w, "retry: 1000\n\n")
	fl.Flush()
	tick := time.NewTicker(15 * time.Second)
	defer tick.Stop()
	for {
		select {
		case <-r.Context().Done():
			return
		case c := <-ch:
			if _, err := fmt.Fprintf(w, "data: %s\n\n", q(c)); err != nil {
				return
			}
			fl.Flush()
		case <-tick.C:
			if _, err := fmt.Fprint(w, ": k\n\n"); err != nil {
				return
			}
			fl.Flush()
		}
	}
}

/* ---------------- http ---------------- */

func handler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		// only this computer, and only pages served by us (blocks other websites / DNS rebinding)
		if r.Host != fmt.Sprintf("127.0.0.1:%d", uiPort) && r.Host != fmt.Sprintf("localhost:%d", uiPort) {
			http.Error(w, "forbidden", 403)
			return
		}
		p := r.URL.Path
		w.Header().Set("X-Content-Type-Options", "nosniff")
		switch {
		case p == "/__nf/show":
			go openWindow(usedPlain)
			w.Write([]byte("ok"))
			return
		case p == "/" || p == "/index.html":
			if r.URL.Query().Get("t") == token {
				http.SetCookie(w, &http.Cookie{Name: "nft", Value: token, Path: "/", HttpOnly: true, SameSite: http.SameSiteStrictMode})
			} else if !authed(r) {
				http.Error(w, "forbidden", 403)
				return
			}
			servePage(w)
			return
		case p == "/logo.png" || strings.HasPrefix(p, "/fonts/"):
			serveStatic(w, r, p)
			return
		}
		if !authed(r) {
			http.Error(w, "forbidden", 403)
			return
		}
		switch {
		case p == "/__nf/ev":
			serveEvents(w, r)
		case p == "/__nf/img":
			serveImg(w, r)
		case strings.HasPrefix(p, "/__nf/b/"):
			if r.Method != "POST" || r.Header.Get("X-NF") != "1" {
				http.Error(w, "bad", 400)
				return
			}
			var args []json.RawMessage
			_ = json.NewDecoder(http.MaxBytesReader(w, r.Body, 8<<20)).Decode(&args)
			out := bridge(strings.TrimPrefix(p, "/__nf/b/"), args)
			w.Header().Set("Content-Type", "text/plain; charset=utf-8")
			w.Header().Set("Cache-Control", "no-store")
			w.Write([]byte(out))
		default:
			http.NotFound(w, r)
		}
	})
}

func authed(r *http.Request) bool {
	c, err := r.Cookie("nft")
	return err == nil && c.Value == token
}

func servePage(w http.ResponseWriter) {
	b, err := os.ReadFile(filepath.Join(appDir, "index.html"))
	if err != nil {
		http.Error(w, "index.html missing", 500)
		return
	}
	page := string(b)
	head := "<script>window.__NFBASE=" + q(srvBase) + ";</script><script>" + shimJS + "</script>"
	if i := strings.Index(page, "<head>"); i >= 0 {
		page = page[:i+6] + head + page[i+6:]
	} else {
		page = head + page
	}
	tail := "<script>" + winUIJS + "</script>"
	if i := strings.LastIndex(page, "</body>"); i >= 0 {
		page = page[:i] + tail + page[i:]
	} else {
		page += tail
	}
	// pictures from our server go through this program (the browser can't verify the server's own certificate)
	page = strings.Replace(page, "function imgLoad(url){", "function imgLoad(url){ url = window.__nfImg ? window.__nfImg(url) : url;", 1)
	w.Header().Set("Content-Type", "text/html; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.Write([]byte(page))
}

func serveStatic(w http.ResponseWriter, r *http.Request, p string) {
	clean := filepath.Clean(filepath.FromSlash(strings.TrimPrefix(p, "/")))
	if strings.Contains(clean, "..") || filepath.IsAbs(clean) {
		http.NotFound(w, r)
		return
	}
	b, err := os.ReadFile(filepath.Join(appDir, clean))
	if err != nil {
		http.NotFound(w, r)
		return
	}
	if t := mime.TypeByExtension(filepath.Ext(clean)); t != "" {
		w.Header().Set("Content-Type", t)
	}
	if strings.HasSuffix(clean, ".woff") {
		w.Header().Set("Content-Type", "font/woff")
	}
	w.Header().Set("Cache-Control", "max-age=86400")
	w.Write(b)
}

func serveImg(w http.ResponseWriter, r *http.Request) {
	path := imagePath(r.URL.Query().Get("u"))
	if path == "" {
		http.NotFound(w, r)
		return
	}
	d, err := serverImage(path)
	if err != nil {
		logf("image %s: %v", path, err)
		http.NotFound(w, r)
		return
	}
	w.Header().Set("Content-Type", imgMime(d))
	w.Header().Set("Cache-Control", "max-age=86400")
	w.Write(d)
}
