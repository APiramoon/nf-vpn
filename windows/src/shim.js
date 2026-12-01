/* NF VPN for Windows: window.AppBridge for the shared app page (the Android app gives the same object). */
(function(){
  var NAMES = ["getConfig","getDevice","getLegacyDevice","getTraffic","pingConfig","tcpPing","update","share","getLog","log",
    "setBars","getState","loadImg","scanStart","scanStop","ispInfo","request","connect","disconnect","openUrl","copy",
    "setServers","curServer","makeShortcut","setLang","getBypass","setBypass","getClip","fetchSub","getIps","listApps","winGet","winSet","leakTest","ipNow"];
  function call(m, args){
    var x = new XMLHttpRequest();
    try {
      x.open("POST", "/__nf/b/" + m, false);
      x.setRequestHeader("X-NF", "1");
      x.setRequestHeader("Content-Type", "application/json");
      x.send(JSON.stringify(args));
      return x.status === 200 ? x.responseText : "";
    } catch(e) { return ""; }
  }
  var B = {};
  NAMES.forEach(function(n){ B[n] = function(){ return call(n, Array.prototype.slice.call(arguments)); }; });
  window.AppBridge = B;
  window.__NFWIN = true;
  document.documentElement.className += " win";

  // answers from the program (like evaluateJavascript on Android)
  var es = new EventSource("/__nf/ev");
  es.onmessage = function(e){ try { (0, eval)(JSON.parse(e.data)); } catch(err) { try { console.log("nf:", err); } catch(_){} } };

  // pictures from our server come through the program (the browser can't check the server's own certificate)
  var base = String(window.__NFBASE || "");
  window.__nfImg = function(u){
    return (u && base && String(u).indexOf(base + "/") === 0) ? "/__nf/img?u=" + encodeURIComponent(u) : u;
  };

  // Esc = the phone's back button
  document.addEventListener("keydown", function(e){
    if (e.key === "Escape" && window.__back) { try { window.__back(); } catch(_){} }
  });

  // phone-only parts: apps outside the VPN, home-screen shortcuts
  var st = document.createElement("style");
  st.textContent = 'html.win .tile[onclick^="bypassSheet"],html.win .tile[onclick^="autoSheet"]{display:none!important}' +
    'html.win ::-webkit-scrollbar{width:6px;height:6px}html.win ::-webkit-scrollbar-thumb{background:rgba(255,255,255,.18);border-radius:6px}' +
    'html.win ::-webkit-scrollbar-track{background:transparent}';
  document.head ? document.head.appendChild(st) : document.documentElement.appendChild(st);
})();
