/*<subengine>*/
/* Subscription engine: turns any subscription (base64 / plain links / Xray JSON) into Xray configs, keeping the
   original names and dropping the "info" entries (remaining data / days / "update daily" ...). Port of xrayconf.py. */
const SUBX = (() => {
  const DIRECT_DNS = "8.8.4.4";
  function b64(s){
    s = String(s).trim().replace(/-/g, "+").replace(/_/g, "/").replace(/\s+/g, "");
    s += "=".repeat((4 - s.length % 4) % 4);
    const bin = atob(s), bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return new TextDecoder("utf-8").decode(bytes);
  }
  const dq = v => { try { return decodeURIComponent(v); } catch(e){ return v; } };
  function qparse(query){ // like urllib.parse.parse_qs(keep_blank_values=True), first value wins
    const o = {};
    String(query || "").split("&").forEach(kv => {
      if (!kv) return;
      const i = kv.indexOf("="), k = dq((i < 0 ? kv : kv.slice(0, i)).replace(/\+/g, " ")), v = i < 0 ? "" : dq(kv.slice(i + 1).replace(/\+/g, " "));
      if (!(k in o)) o[k] = v;
    });
    return o;
  }
  const q = (p, k, d = "") => (p[k] !== undefined && p[k] !== "") ? dq(String(p[k])) : d;

  function stream(net, security, p, hostDefault){
    net = String(net || "tcp").toLowerCase();
    if (net === "splithttp") net = "xhttp";
    const ss = {network: net};
    security = String(security || "none").toLowerCase();
    const sni = q(p, "sni") || q(p, "host") || hostDefault || "", fp = q(p, "fp");
    const alpn = q(p, "alpn").split(",").filter(Boolean);
    if (security === "tls") {
      const tls = {serverName: sni};
      const pcs = q(p, "pcs");
      if (pcs) tls.pinnedPeerCertSha256 = pcs;
      else if (["1", "true"].includes(q(p, "allowInsecure")) || ["1", "true"].includes(q(p, "insecure"))) tls.allowInsecure = true;
      if (fp) tls.fingerprint = fp;
      if (alpn.length) tls.alpn = alpn;
      ss.security = "tls"; ss.tlsSettings = tls;
    } else if (security === "reality") {
      ss.security = "reality";
      ss.realitySettings = {serverName: sni, fingerprint: fp || "chrome", publicKey: q(p, "pbk"), shortId: q(p, "sid"), spiderX: q(p, "spx")};
    } else ss.security = "none";
    const host = q(p, "host"), path = q(p, "path", "/");
    if (net === "ws") { ss.wsSettings = {path, headers: host ? {Host: host} : {}}; if (host) ss.wsSettings.host = host; }
    else if (net === "grpc") ss.grpcSettings = {serviceName: q(p, "serviceName") || q(p, "path").replace(/^\/+/, ""), multiMode: q(p, "mode") === "multi"};
    else if (net === "httpupgrade") ss.httpupgradeSettings = {path, host};
    else if (net === "xhttp") { const x = {path, host, mode: q(p, "mode", "auto")}; const ex = q(p, "extra"); if (ex) { try { x.extra = JSON.parse(ex); } catch(e){} } ss.xhttpSettings = x; }
    else if (net === "h2" || net === "http") { ss.network = "http"; ss.httpSettings = {path, host: host.split(",").filter(Boolean)}; }
    else if (net === "tcp" && q(p, "headerType") === "http") ss.tcpSettings = {header: {type: "http", request: {path: [path], headers: {Host: host.split(",").filter(Boolean)}}}};
    return ss;
  }

  function split(link){ // scheme://user@host:port?query#frag
    const m = /^([a-z0-9+.-]+):\/\/(.*)$/i.exec(link); if (!m) return null;
    let rest = m[2], frag = "", query = "";
    const h = rest.indexOf("#"); if (h >= 0) { frag = rest.slice(h + 1); rest = rest.slice(0, h); }
    const qi = rest.indexOf("?"); if (qi >= 0) { query = rest.slice(qi + 1); rest = rest.slice(0, qi); }
    rest = rest.replace(/\/+$/, "");
    const at = rest.lastIndexOf("@"), user = at >= 0 ? rest.slice(0, at) : "", hp = at >= 0 ? rest.slice(at + 1) : rest;
    let host = hp, port = null;
    const v6 = /^\[([^\]]+)\](?::(\d+))?$/.exec(hp);
    if (v6) { host = v6[1]; port = v6[2] ? +v6[2] : null; }
    else { const c = hp.lastIndexOf(":"); if (c >= 0) { host = hp.slice(0, c); port = +hp.slice(c + 1); } }
    return {scheme: m[1].toLowerCase(), user, host: host.toLowerCase(), port, query, frag};
  }

  function parseLink(link){
    link = String(link).trim();
    try {
      if (link.startsWith("vmess://")) {
        const j = JSON.parse(b64(link.slice(8)));
        const p = {}; Object.keys(j).forEach(k => { if (j[k] !== null && j[k] !== "") p[k] = String(j[k]); });
        if (!("sni" in p)) p.sni = String(j.sni || j.host || "");
        const ob = {protocol: "vmess", settings: {vnext: [{address: j.add, port: parseInt(j.port), users: [{id: j.id, alterId: parseInt(j.aid || 0), security: j.scy || "auto"}]}]},
                    streamSettings: stream(j.net, j.tls || "none", p, j.add)};
        if (!j.add || !j.id || !(parseInt(j.port) > 0)) return null;
        return {ob, name: j.ps || j.add, host: String(j.add), port: parseInt(j.port), id: String(j.id)};
      }
      const u = split(link); if (!u || !u.host) return null;
      const p = qparse(u.query), name = dq(u.frag) || u.host;
      if (u.scheme === "vless") {
        const user = {id: dq(u.user), encryption: q(p, "encryption", "none")};
        if (q(p, "flow")) user.flow = q(p, "flow");
        return {ob: {protocol: "vless", settings: {vnext: [{address: u.host, port: u.port, users: [user]}]},
                     streamSettings: stream(q(p, "type", "tcp"), q(p, "security", "none"), p, u.host)}, name, host: u.host, port: u.port, id: user.id};
      }
      if (u.scheme === "trojan") {
        return {ob: {protocol: "trojan", settings: {servers: [{address: u.host, port: u.port, password: dq(u.user)}]},
                     streamSettings: stream(q(p, "type", "tcp"), q(p, "security", "tls"), p, u.host)}, name, host: u.host, port: u.port, id: dq(u.user)};
      }
      if (u.scheme === "ss") {
        let ui = dq(u.user || "");
        if (ui.indexOf(":") < 0) ui = b64(ui);
        const c = ui.indexOf(":"); if (c < 0) return null;
        return {ob: {protocol: "shadowsocks", settings: {servers: [{address: u.host, port: u.port, method: ui.slice(0, c), password: ui.slice(c + 1)}]},
                     streamSettings: {network: "tcp", security: "none"}}, name, host: u.host, port: u.port, id: ui};
      }
    } catch(e) {}
    return null;
  }

  function serverDomains(ob){
    const st = ob.settings || {}, out = [];
    (st.vnext || []).concat(st.servers || []).forEach(it => { const h = String(it.address || ""); if (h && !/^[\d.]+$/.test(h) && h.indexOf(":") < 0) out.push(h); });
    return out;
  }
  function fullConfig(outbound, mtu){
    const ob = JSON.parse(JSON.stringify(outbound));
    ob.tag = "proxy";
    if (!ob.mux) ob.mux = {enabled: false};
    ob.streamSettings = ob.streamSettings || {}; ob.streamSettings.sockopt = ob.streamSettings.sockopt || {};
    ob.streamSettings.sockopt.domainStrategy = "UseIPv4";
    const domains = serverDomains(ob);
    let servers = ["1.1.1.1", "8.8.8.8"];
    if (domains.length) servers = [{address: DIRECT_DNS, domains: domains.map(d => "full:" + d), skipFallback: true}].concat(servers);
    return {
      log: {loglevel: "warning"},
      dns: {servers, queryStrategy: "UseIPv4"},
      inbounds: [{tag: "tun-in", protocol: "tun", settings: {name: "xray0", mtu: mtu || 1500, userLevel: 0},
                  sniffing: {enabled: true, destOverride: ["http", "tls", "quic"], routeOnly: true}},
                 {tag: "http-in", listen: "127.0.0.1", port: 10809, protocol: "http", settings: {}}],
      outbounds: [ob, {tag: "direct", protocol: "freedom", settings: {domainStrategy: "UseIP"}},
                  {tag: "block", protocol: "blackhole"}, {tag: "dns-out", protocol: "dns"}],
      routing: {domainStrategy: "AsIs", rules: [
        {type: "field", inboundTag: ["tun-in"], port: 53, outboundTag: "dns-out"},
        {type: "field", ip: [DIRECT_DNS], port: 53, outboundTag: "direct"},
        {type: "field", ip: ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16", "fc00::/7", "fe80::/10"], outboundTag: "direct"}]},
      policy: {levels: {"0": {handshake: 8, connIdle: 300}}},
    };
  }

  /* ---- "info" entries: remaining data / days / update notices / channel ads, not real servers ---- */
  const FLAG = /[\u{1F1E6}-\u{1F1FF}]{2}/u;
  const STRONG = /(remain|left|expire|expiry|days?\s*(left|remaining)|traffic|usage|reset|renew|update|upgrade|refresh|باقی|باقیمانده|مانده|انقضا|منقضی|تمدید|حجم|مصرف|اعتبار|آپدیت|اپدیت|بروز\s?رسانی|به[‌ ]?روز|روز\s*دیگ|روز\s*مانده|زمان\s*(باقی|مانده)|وضعیت|status|unlimited|نامحدود)/i;
  const WEAK = /(\d+(\.\d+)?\s*(gb|mb|tb|gib|mib|گیگ|مگ)\b|\d+\s*(d|day|days|h|hour|hours|روز|ساعت)\b|channel|کانال|support|پشتیبانی|telegram|تلگرام|@|ℹ️|⏳|📅|🔋|📊|⌛|⏰|🕐|🔄|❗|⚠️|‼️|📢|📣|🆔|👤)/i;
  const DUMMY_HOST = /^(127\.\d+\.\d+\.\d+|0\.0\.0\.0|localhost|1\.1\.1\.1|1\.0\.0\.1|8\.8\.8\.8|8\.8\.4\.4|example\.(com|org|net)|google\.com|www\.google\.com|0\.0\.0\.1)$/i;
  function isInfo(e){
    const n = String(e.name || "");
    if (DUMMY_HOST.test(e.host || "") || !(e.port > 1 && e.port < 65536) || /^0{8}-0{4}-0{4}-0{4}-0{12}$/.test(e.id || "")) return true;
    if (STRONG.test(n)) return true;
    if (!FLAG.test(n) && WEAK.test(n)) return true;
    return false;
  }

  function fromJson(text){ // Xray JSON subscriptions (array of full configs, e.g. Marzban "v2ray-json")
    let arr; try { arr = JSON.parse(text); } catch(e){ return null; }
    if (!Array.isArray(arr)) arr = [arr];
    const out = [];
    arr.forEach(c => {
      if (!c || !Array.isArray(c.outbounds)) return;
      const ob = c.outbounds.find(o => o && o.tag === "proxy") || c.outbounds.find(o => o && /vless|vmess|trojan|shadowsocks|hysteria/.test(o.protocol || ""));
      if (!ob) return;
      const st = ob.settings || {}, v = (st.vnext || st.servers || [])[0] || {};
      const clean = {protocol: ob.protocol, settings: ob.settings, streamSettings: ob.streamSettings || {}};
      if (ob.mux) clean.mux = ob.mux;
      out.push({ob: clean, name: c.remarks || v.address || ob.protocol, host: String(v.address || ""), port: +v.port, id: String(((v.users || [])[0] || {}).id || v.password || "")});
    });
    return out;
  }

  function parse(text){
    let t = String(text || "").trim(), entries;
    if (t[0] === "[" || t[0] === "{") entries = fromJson(t);
    if (!entries) {
      if (t.indexOf("://") < 0) { try { t = b64(t); } catch(e){ return {items: [], hidden: [], bad: 0, error: "format"}; } }
      if (/^\s*(proxies:|port:|mixed-port:)/m.test(t) && t.indexOf("://") < 0) return {items: [], hidden: [], bad: 0, error: "clash"};
      const links = t.split(/\r?\n/).map(s => s.trim()).filter(s => /^[a-z0-9]+:\/\//i.test(s));
      entries = []; let bad = 0;
      links.forEach(l => { const e = parseLink(l); if (e) entries.push(e); else bad++; });
      entries.bad = bad;
    }
    const items = [], hidden = [], seen = new Set();
    entries.forEach(e => {
      if (isInfo(e)) { hidden.push(String(e.name || "")); return; }
      const key = JSON.stringify(e.ob);
      if (seen.has(key)) return; seen.add(key);
      items.push({name: String(e.name || e.host), config: JSON.stringify(fullConfig(e.ob)), host: e.host, port: e.port});
    });
    return {items, hidden, bad: entries.bad || 0, error: items.length ? "" : (hidden.length ? "only_info" : "empty")};
  }

  function info(h){ // subscription-userinfo: upload=1; download=2; total=3; expire=4
    const o = {};
    String(h || "").split(";").forEach(p => { const kv = p.split("="); if (kv.length === 2) o[kv[0].trim().toLowerCase()] = parseInt(kv[1].trim()) || 0; });
    return o;
  }
  function title(h){
    h = String(h || "").trim(); if (!h) return "";
    if (h.startsWith("base64:")) { try { return b64(h.slice(7)).trim(); } catch(e){ return ""; } }
    return h;
  }
  return {parse, parseLink, fullConfig, isInfo, info, title, b64};
})();
/*</subengine>*/
