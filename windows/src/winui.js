/* NF VPN for Windows: the Windows-only parts of the page (settings, leak protection, the address websites see). */
(function(){
  if (!window.__NFWIN || !window.AppBridge) return;
  var B = window.AppBridge;
  function $(id){ return document.getElementById(id); }
  function esc(t){ return String(t == null ? "" : t).replace(/[&<>"']/g, function(c){ return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]; }); }
  var EN = {"VPN خاموشه؛ این آی‌پی واقعی شماست": "VPN is off: this is your real IP", "آی‌پی شما از دید سایت‌ها": "Your IP as websites see it", "آی‌پی و سرورهای DNS‌ای که سایت‌ها از این کامپیوتر می‌بینن رو بررسی می‌کنه. برای نتیجه‌ی درست اول وصل شو.": "Checks the IP and DNS servers websites see from this computer. Connect first for a meaningful result.", "آی‌پی واقعی": "Real IP", "آی‌پی گرفته نشد؛ برای تلاش دوباره بزن": "Couldn't get the IP; tap to retry", "آی‌پی‌ای که سایت‌ها و برنامه‌ها می‌بینن": "The IP websites and apps see", "ببین سایت‌ها دقیقاً چی می‌بینن": "See exactly what websites see", "بستن": "Close", "تست نشت آی‌پی و DNS": "IP & DNS leak test", "تغییر حالت از اتصال بعدی اعمال می‌شه.": "Changes apply from the next connection.", "حالت «کل سیستم» با سرویس NF VPN کار می‌کنه و هیچ برنامه‌ای نمی‌تونه آی‌پی یا DNS واقعی رو لو بده.": "“Whole system” runs through the NF VPN service: no app can reveal your real IP or DNS.", "در حال تست… (حدود ۱۰ ثانیه)": "Testing… (about 10 seconds)", "در حال گرفتن آی‌پی…": "Getting your IP…", "سرورهای DNS": "DNS servers", "سرویس NF VPN نصب نیست؛ برای حالت «کل سیستم» و ضد نشت، برنامه رو با فایل نصبی (Setup) نصب کن.": "The NF VPN service isn't installed. For “Whole system” and leak protection, install the app with the Setup file.", "شروع تست": "Start test", "ضد نشت DNS": "DNS leak protection", "فقط مرورگرها و برنامه‌های سازگار": "Browsers and compatible apps only", "قفل ضد نشت روشن": "Kill switch on", "همه‌ی برنامه‌ها و بازی‌ها · پیشنهادی": "Every app and game · recommended", "وقتی وصلی، هیچ برنامه‌ای جز از داخل VPN به اینترنت راه نداره؛ DNS و IPv6 هم بسته‌ست.": "While connected, no app can reach the internet except through the VPN; DNS and IPv6 are locked too.", "ویندوز: حالت اتصال و ضد نشت": "Windows: connection mode & leak protection", "پروکسی": "Proxy", "کل سیستم": "Whole system", "⚠️ VPN خاموشه؛ این‌ها اطلاعات واقعی شماست. وصل شو و دوباره تست کن.": "⚠️ VPN is off: this is your real information. Connect and test again.", "⚠️ در حالت «پروکسی» بعضی برنامه‌ها و DNS بیرون از VPN می‌رن. برای ضد نشت کامل، حالت «کل سیستم» رو انتخاب کن.": "⚠️ In Proxy mode some apps and DNS go outside the VPN. Choose “Whole system” for full leak protection.", "⚠️ نشت پیدا شد. «قفل ضد نشت» رو روشن کن و دوباره وصل شو.": "⚠️ A leak was found. Turn on the kill switch and reconnect.", "✅ هیچ نشتی پیدا نشد؛ سایت‌ها فقط آی‌پی و DNS سرور VPN رو می‌بینن.": "✅ No leaks: websites only see the VPN server's IP and DNS.", "🔍 تست نشت آی‌پی و DNS": "🔍 IP & DNS leak test", "🔒 قفل ضد نشت (Kill Switch)": "🔒 Kill switch", "🚀 اجرا با روشن شدن ویندوز": "🚀 Start with Windows", "🛡 پروکسی": "🛡 Proxy", "🛡 کل سیستم": "🛡 Whole system", "🪟 ویندوز: حالت اتصال": "🪟 Windows: connection mode", "برای اعمال، یه بار قطع و وصل کن": "Disconnect and reconnect to apply", "سرویس تست DNS در دسترس نبود": "The DNS test service wasn't reachable"};
  function isEn(){ try { return typeof LANG !== "undefined" && LANG === "en"; } catch(e){ return false; } }
  function tr(k){ return isEn() && EN[k] ? EN[k] : k; }
  function say(m){ try { toast(tr(m)); } catch(e){} }
  function W(){ try { return JSON.parse(B.winGet() || "{}"); } catch(e){ return {}; } }

  var css = document.createElement("style");
  css.textContent =
    '.nfip{margin:12px auto 0;max-width:340px;display:flex;align-items:center;gap:10px;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:9px 12px;cursor:pointer;text-align:start;transition:border-color .3s}' +
    '.nfip .fl{font-size:22px;line-height:1;flex:none}.nfip .tx{flex:1;min-width:0}.nfip b{display:block;font:700 14.5px "Mono",ui-monospace,monospace;direction:ltr;text-align:start;letter-spacing:.2px}' +
    '.nfip small{display:block;font-size:11.5px;color:var(--hint);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}' +
    '.nfip .bd{flex:none;font-size:11px;font-weight:700;border-radius:99px;padding:3px 9px}' +
    '.nfip.safe{border-color:rgba(95,227,176,.45)}.nfip.safe .bd{background:rgba(95,227,176,.14);color:var(--mint)}' +
    '.nfip.open .bd{background:rgba(255,177,90,.14);color:var(--plasma)}.nfip.wait b{opacity:.5}' +
    '.nfmode{display:flex;gap:8px;margin:8px 0}.nfmode button{flex:1;border:1px solid var(--line);background:var(--card);border-radius:14px;padding:11px 8px;text-align:center;font-size:13px;line-height:1.5}' +
    '.nfmode button b{display:block;font-size:14px}.nfmode button.on{border-color:var(--mint);box-shadow:inset 0 0 0 1px var(--mint)}.nfmode button:disabled{opacity:.45}' +
    '.nfnote{font-size:12.5px;color:var(--hint);margin:6px 2px;line-height:1.8}.nfwarn{color:var(--plasma)}' +
    '.nfres{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:12px 14px;margin:10px 0;font-size:13.5px;line-height:1.9;display:none}' +
    '.nfres.on{display:block}.nfres .ok{color:var(--mint);font-weight:700}.nfres .bad{color:var(--nova);font-weight:700}' +
    '.nfres .dl{direction:ltr;text-align:start;font:12.5px "Mono",ui-monospace,monospace;opacity:.85}';
  document.head.appendChild(css);

  /* ---------- the address card on the home page ---------- */
  var center = $("timer") || $("sub");
  if (center && center.parentNode) {
    var card = document.createElement("button");
    card.className = "nfip wait"; card.id = "nfip"; card.type = "button";
    card.innerHTML = '<span class="fl">🌐</span><span class="tx"><b id="nfipa">…</b><small id="nfipb">' + esc(tr("در حال گرفتن آی‌پی…")) + '</small></span><span class="bd" id="nfipc"></span>';
    card.onclick = function(){ card.className = "nfip wait"; B.ipNow(); };
    center.parentNode.insertBefore(card, center.nextSibling);
  }
  window.__nfIp = function(j){
    var c = $("nfip"); if (!c) return;
    if (!j) { c.className = "nfip open"; $("nfipa").textContent = "—"; $("nfipb").textContent = tr("آی‌پی گرفته نشد؛ برای تلاش دوباره بزن"); $("nfipc").textContent = ""; return; }
    var safe = !!j.vpn;
    c.className = "nfip " + (safe ? "safe" : "open");
    c.querySelector(".fl").textContent = j.flag || "🌐";
    $("nfipa").textContent = j.ip || "—";
    $("nfipb").textContent = [j.city, j.country].filter(Boolean).join("، ") + (j.isp ? " · " + j.isp : "");
    $("nfipc").textContent = safe ? (j.mode === "tun" ? tr("🛡 کل سیستم") : tr("🛡 پروکسی")) : tr("آی‌پی واقعی");
    c.title = safe ? tr("آی‌پی‌ای که سایت‌ها و برنامه‌ها می‌بینن") : tr("VPN خاموشه؛ این آی‌پی واقعی شماست");
  };
  setTimeout(function(){ B.ipNow(); }, 1200);

  /* ---------- settings: a Windows group ---------- */
  var set = document.querySelector("#t-settings .sgroup");
  if (set) {
    var g = document.createElement("div"); g.className = "sgroup";
    g.innerHTML = '<button class="srow" onclick="nfWinSheet(true)"><span class="ti t4"><svg class="i"><use href="#i-zap"/></svg></span>' +
      '<span class="tx"><b>' + esc(tr("ویندوز: حالت اتصال و ضد نشت")) + '</b><small id="nfwsum">—</small></span></button>' +
      '<button class="srow" onclick="nfLeakSheet(true)"><span class="ti t1"><svg class="i"><use href="#i-radar"/></svg></span>' +
      '<span class="tx"><b>' + esc(tr("تست نشت آی‌پی و DNS")) + '</b><small>' + esc(tr("ببین سایت‌ها دقیقاً چی می‌بینن")) + '</small></span></button>';
    set.parentNode.insertBefore(g, set.nextSibling);
  }

  var sh = document.createElement("div");
  sh.className = "sheet"; sh.id = "nfwin";
  sh.onclick = function(e){ if (e.target === sh) nfWinSheet(false); };
  sh.innerHTML = '<div class="box"><h3>' + esc(tr("🪟 ویندوز: حالت اتصال")) + '</h3>' +
    '<div class="nfmode"><button id="nfm-tun" onclick="nfSet(\'mode\',\'tun\')"><b>🛡 ' + esc(tr("کل سیستم")) + '</b>' + esc(tr("همه‌ی برنامه‌ها و بازی‌ها · پیشنهادی")) + '</button>' +
    '<button id="nfm-proxy" onclick="nfSet(\'mode\',\'proxy\')"><b>🌐 ' + esc(tr("پروکسی")) + '</b>' + esc(tr("فقط مرورگرها و برنامه‌های سازگار")) + '</button></div>' +
    '<p class="nfnote" id="nfmnote"></p>' +
    '<div class="shrow"><div><b>' + esc(tr("🔒 قفل ضد نشت (Kill Switch)")) + '</b><div class="nfnote" style="margin:2px 0 0">' +
      esc(tr("وقتی وصلی، هیچ برنامه‌ای جز از داخل VPN به اینترنت راه نداره؛ DNS و IPv6 هم بسته‌ست.")) + '</div></div><button class="sw" id="nfstrict" onclick="nfSet(\'strict\', this.classList.contains(\'on\') ? \'0\' : \'1\')"></button></div>' +
    '<div class="shrow"><div><b>' + esc(tr("🚀 اجرا با روشن شدن ویندوز")) + '</b></div><button class="sw" id="nfstart" onclick="nfSet(\'startup\', this.classList.contains(\'on\') ? \'0\' : \'1\')"></button></div>' +
    '<p class="nfnote">' + esc(tr("تغییر حالت از اتصال بعدی اعمال می‌شه.")) + '</p>' +
    '<button class="btn closeb" onclick="nfWinSheet(false)">' + esc(tr("بستن")) + '</button></div>';
  document.body.appendChild(sh);

  var lk = document.createElement("div");
  lk.className = "sheet"; lk.id = "nfleak";
  lk.onclick = function(e){ if (e.target === lk) nfLeakSheet(false); };
  lk.innerHTML = '<div class="box"><h3>' + esc(tr("🔍 تست نشت آی‌پی و DNS")) + '</h3>' +
    '<p class="nfnote">' + esc(tr("آی‌پی و سرورهای DNS‌ای که سایت‌ها از این کامپیوتر می‌بینن رو بررسی می‌کنه. برای نتیجه‌ی درست اول وصل شو.")) + '</p>' +
    '<div class="nfres" id="nfleakres"></div>' +
    '<button class="btn primary" style="width:100%" id="nfleakgo" onclick="nfLeakRun()">' + esc(tr("شروع تست")) + '</button>' +
    '<button class="btn closeb" onclick="nfLeakSheet(false)">' + esc(tr("بستن")) + '</button></div>';
  document.body.appendChild(lk);

  function paint(w){
    w = w || W();
    var t = $("nfm-tun"), p = $("nfm-proxy");
    if (t) { t.classList.toggle("on", w.mode === "tun" && w.service); p.classList.toggle("on", !(w.mode === "tun" && w.service)); t.disabled = !w.service; }
    var n = $("nfmnote");
    if (n) n.innerHTML = w.service ? esc(tr("حالت «کل سیستم» با سرویس NF VPN کار می‌کنه و هیچ برنامه‌ای نمی‌تونه آی‌پی یا DNS واقعی رو لو بده."))
      : '<span class="nfwarn">' + esc(tr("سرویس NF VPN نصب نیست؛ برای حالت «کل سیستم» و ضد نشت، برنامه رو با فایل نصبی (Setup) نصب کن.")) + '</span>';
    var s = $("nfstrict"); if (s) { s.classList.toggle("on", !!w.strict); s.disabled = !w.service; }
    var u = $("nfstart"); if (u) u.classList.toggle("on", !!w.startup);
    var sum = $("nfwsum");
    if (sum) sum.textContent = (w.mode === "tun" && w.service ? tr("کل سیستم") : tr("پروکسی")) + (w.service && w.mode === "tun" ? " · " + (w.strict ? tr("قفل ضد نشت روشن") : tr("ضد نشت DNS")) : "");
  }
  window.nfWinSheet = function(on){ if (on) paint(); sh.classList.toggle("on", on); };
  window.nfSet = function(k, v){
    var w; try { w = JSON.parse(B.winSet(k, v) || "{}"); } catch(e){ w = W(); }
    paint(w);
    var st = ""; try { st = String(B.getState()); } catch(e){}
    if ((k === "mode" || k === "strict") && (st.indexOf("connected") === 0 || st === "noping")) say("برای اعمال، یه بار قطع و وصل کن");
  };
  window.nfLeakSheet = function(on){ lk.classList.toggle("on", on); };
  window.nfLeakRun = function(){
    var r = $("nfleakres"); r.className = "nfres on"; r.innerHTML = "⏳ " + esc(tr("در حال تست… (حدود ۱۰ ثانیه)"));
    $("nfleakgo").disabled = true;
    B.leakTest("l" + Date.now());
  };
  window.__nfLeak = function(id, j){
    $("nfleakgo").disabled = false;
    var r = $("nfleakres"), h = "", ip = j.ip || {};
    var homeCodes = {"IR": 1};
    h += "<div><b>" + esc(tr("آی‌پی شما از دید سایت‌ها")) + ":</b> <span class=\"dl\">" + esc(ip.ip || "—") + "</span> " + esc(ip.flag || "") + " " + esc([ip.country, ip.isp].filter(Boolean).join(" · ")) + "</div>";
    var leakIP = !j.vpn || homeCodes[ip.country_code];
    var dns = j.dns || [], bad = dns.filter(function(d){ return homeCodes[d.code]; });
    h += "<div style=\"margin-top:6px\"><b>" + esc(tr("سرورهای DNS")) + ":</b></div>";
    if (j.dnsError) h += "<div class=\"nfnote\">" + esc(tr(j.dnsError)) + "</div>";
    dns.slice(0, 8).forEach(function(d){ h += "<div class=\"dl\">" + esc(d.ip) + " — " + esc(d.country || "") + " · " + esc(d.isp || "") + "</div>"; });
    if (!dns.length && !j.dnsError) h += "<div class=\"nfnote\">—</div>";
    var ok = j.vpn && !leakIP && !bad.length && dns.length;
    h += "<div style=\"margin-top:8px\" class=\"" + (ok ? "ok" : "bad") + "\">" +
      (ok ? esc(tr("✅ هیچ نشتی پیدا نشد؛ سایت‌ها فقط آی‌پی و DNS سرور VPN رو می‌بینن."))
          : !j.vpn ? esc(tr("⚠️ VPN خاموشه؛ این‌ها اطلاعات واقعی شماست. وصل شو و دوباره تست کن."))
          : (j.mode === "proxy" ? esc(tr("⚠️ در حالت «پروکسی» بعضی برنامه‌ها و DNS بیرون از VPN می‌رن. برای ضد نشت کامل، حالت «کل سیستم» رو انتخاب کن."))
                                : esc(tr("⚠️ نشت پیدا شد. «قفل ضد نشت» رو روشن کن و دوباره وصل شو.")))) + "</div>";
    r.className = "nfres on";
    r.innerHTML = h;
  };

  // Esc closes these too
  document.addEventListener("keydown", function(e){
    if (e.key !== "Escape") return;
    if (sh.classList.contains("on")) { nfWinSheet(false); e.stopImmediatePropagation(); }
    else if (lk.classList.contains("on")) { nfLeakSheet(false); e.stopImmediatePropagation(); }
  }, true);
  paint();
})();
