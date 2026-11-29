"""Turns panel share links (vless:// vmess:// trojan:// ss://) into complete Xray configs for the Android VPN app.

Each config: TUN inbound (the app passes the tunnel file descriptor), one proxy outbound, direct + block,
DNS through the proxy, private/LAN traffic direct. No geoip/geosite files are needed.
"""
import base64
import json
from urllib.parse import parse_qs, unquote, urlsplit


def add_pcs(link, pcs):
    """Adds the server certificate's SHA-256 (pcs=...) to a vless/trojan TLS share link that doesn't have one."""
    if not pcs or not link.startswith(("vless://", "trojan://")):
        return link
    base, frag = (link.split("#", 1) + [""])[:2]
    head, _, query = base.partition("?")
    params = parse_qs(query, keep_blank_values=True)
    if _q(params, "security").lower() != "tls" or "pcs" in params:
        return link
    query = (query + "&" if query else "") + "pcs=" + pcs
    return head + "?" + query + ("#" + frag if frag else "")


def add_pcs_all(links, pcs):
    return [add_pcs(l, pcs) for l in (links or []) if l]


def _b64(s):
    s = s.strip().replace("-", "+").replace("_", "/")
    return base64.b64decode(s + "=" * (-len(s) % 4)).decode("utf-8", "ignore")


def _q(params, key, default=""):
    v = params.get(key)
    return unquote(v[0]) if v and v[0] != "" else default


def _stream(net, security, params, host_default=""):
    """streamSettings from the usual share-link parameters."""
    net = (net or "tcp").lower()
    if net == "splithttp":
        net = "xhttp"
    ss = {"network": net}
    security = (security or "none").lower()
    sni = _q(params, "sni") or _q(params, "host") or host_default
    fp = _q(params, "fp")
    alpn = [a for a in _q(params, "alpn").split(",") if a]
    if security == "tls":
        tls = {"serverName": sni}
        pcs = _q(params, "pcs")
        if pcs:
            tls["pinnedPeerCertSha256"] = pcs  # trusts exactly this certificate (replaces the deprecated allowInsecure)
        elif _q(params, "allowInsecure") in ("1", "true") or _q(params, "insecure") in ("1", "true"):
            tls["allowInsecure"] = True
        if fp:
            tls["fingerprint"] = fp
        if alpn:
            tls["alpn"] = alpn
        ss["security"] = "tls"
        ss["tlsSettings"] = tls
    elif security == "reality":
        ss["security"] = "reality"
        ss["realitySettings"] = {"serverName": sni, "fingerprint": fp or "chrome", "publicKey": _q(params, "pbk"),
                                 "shortId": _q(params, "sid"), "spiderX": _q(params, "spx")}
    else:
        ss["security"] = "none"

    host, path = _q(params, "host"), _q(params, "path", "/")
    if net == "ws":
        ss["wsSettings"] = {"path": path, "headers": {"Host": host} if host else {}}
        if host:
            ss["wsSettings"]["host"] = host
    elif net == "grpc":
        ss["grpcSettings"] = {"serviceName": _q(params, "serviceName") or _q(params, "path").lstrip("/"),
                              "multiMode": _q(params, "mode") == "multi"}
    elif net == "httpupgrade":
        ss["httpupgradeSettings"] = {"path": path, "host": host}
    elif net == "xhttp":
        x = {"path": path, "host": host, "mode": _q(params, "mode", "auto")}
        extra = _q(params, "extra")
        if extra:
            try:
                x["extra"] = json.loads(extra)
            except ValueError:
                pass
        ss["xhttpSettings"] = x
    elif net in ("h2", "http"):
        ss["network"] = "http"
        ss["httpSettings"] = {"path": path, "host": [h for h in host.split(",") if h]}
    elif net == "tcp" and _q(params, "headerType") == "http":
        ss["tcpSettings"] = {"header": {"type": "http", "request": {"path": [path], "headers": {"Host": [h for h in host.split(",") if h]}}}}
    return ss


def parse_link(link):
    """Returns (outbound dict, display name) or (None, None) for unsupported links."""
    link = link.strip()
    try:
        if link.startswith("vmess://"):
            j = json.loads(_b64(link[8:]))
            params = {k: [str(v)] for k, v in j.items() if v not in (None, "")}
            params.setdefault("sni", [str(j.get("sni") or j.get("host") or "")])
            ob = {"protocol": "vmess", "settings": {"vnext": [{"address": j["add"], "port": int(j["port"]), "users": [
                {"id": j["id"], "alterId": int(j.get("aid") or 0), "security": j.get("scy") or "auto"}]}]},
                  "streamSettings": _stream(j.get("net"), j.get("tls") or "none", params, j["add"])}
            return ob, j.get("ps") or j["add"]
        u = urlsplit(link)
        params = parse_qs(u.query, keep_blank_values=True)
        name = unquote(u.fragment) or u.hostname
        if u.scheme == "vless":
            user = {"id": unquote(u.username), "encryption": _q(params, "encryption", "none")}
            if _q(params, "flow"):
                user["flow"] = _q(params, "flow")
            ob = {"protocol": "vless", "settings": {"vnext": [{"address": u.hostname, "port": u.port, "users": [user]}]},
                  "streamSettings": _stream(_q(params, "type", "tcp"), _q(params, "security", "none"), params, u.hostname)}
            return ob, name
        if u.scheme == "trojan":
            ob = {"protocol": "trojan", "settings": {"servers": [{"address": u.hostname, "port": u.port, "password": unquote(u.username)}]},
                  "streamSettings": _stream(_q(params, "type", "tcp"), _q(params, "security", "tls"), params, u.hostname)}
            return ob, name
        if u.scheme == "ss":
            userinfo = unquote(u.username or "")
            if ":" not in userinfo:
                userinfo = _b64(userinfo)
            method, password = userinfo.split(":", 1)
            ob = {"protocol": "shadowsocks", "settings": {"servers": [{"address": u.hostname, "port": u.port, "method": method, "password": password}]},
                  "streamSettings": {"network": "tcp", "security": "none"}}
            return ob, name
    except (ValueError, KeyError, TypeError, IndexError):
        return None, None
    return None, None


DIRECT_DNS = "8.8.4.4"  # only used to find the proxy server's own address, outside the tunnel


def _server_domains(ob):
    st = ob.get("settings") or {}
    out = []
    for item in (st.get("vnext") or []) + (st.get("servers") or []):
        host = str(item.get("address") or "")
        if host and not host.replace(".", "").isdigit() and ":" not in host:
            out.append(host)
    return out


def full_config(outbound, mtu=1500):
    ob = json.loads(json.dumps(outbound))
    ob["tag"] = "proxy"
    ob.setdefault("mux", {"enabled": False})
    # resolve the proxy's own domain with Xray's DNS (not Android's), over a direct DNS server
    ob.setdefault("streamSettings", {}).setdefault("sockopt", {})["domainStrategy"] = "UseIPv4"
    domains = _server_domains(ob)
    servers = ["1.1.1.1", "8.8.8.8"]
    if domains:
        servers = [{"address": DIRECT_DNS, "domains": ["full:" + d for d in domains], "skipFallback": True}] + servers
    return {
        "log": {"loglevel": "warning"},
        "dns": {"servers": servers, "queryStrategy": "UseIPv4"},
        "inbounds": [{"tag": "tun-in", "protocol": "tun", "settings": {"name": "xray0", "mtu": mtu, "userLevel": 0},
                      "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"], "routeOnly": True}},
                     # local proxy the app itself uses (it is outside the tunnel), e.g. to download updates through the VPN
                     {"tag": "http-in", "listen": "127.0.0.1", "port": 10809, "protocol": "http", "settings": {}}],
        "outbounds": [ob, {"tag": "direct", "protocol": "freedom", "settings": {"domainStrategy": "UseIP"}},
                      {"tag": "block", "protocol": "blackhole"}, {"tag": "dns-out", "protocol": "dns"}],
        "routing": {"domainStrategy": "AsIs", "rules": [
            {"type": "field", "inboundTag": ["tun-in"], "port": 53, "outboundTag": "dns-out"},
            {"type": "field", "ip": [DIRECT_DNS], "port": 53, "outboundTag": "direct"},
            {"type": "field", "ip": ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16", "fc00::/7", "fe80::/10"],
             "outboundTag": "direct"},
        ]},
        "policy": {"levels": {"0": {"handshake": 8, "connIdle": 300}}},
    }


def configs_from_links(links, limit=8):
    """[{name, config(json str)}] for every supported link (first `limit`)."""
    out = []
    for link in links:
        ob, name = parse_link(link)
        if ob:
            out.append({"name": name, "config": json.dumps(full_config(ob), ensure_ascii=False)})
        if len(out) >= limit:
            break
    return out
