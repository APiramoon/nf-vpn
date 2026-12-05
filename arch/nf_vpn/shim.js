(function () {
  if (window.AppBridge) return;

  function callSync(method, args) {
    var xhr = new XMLHttpRequest();
    xhr.open("POST", "/bridge", false);
    xhr.setRequestHeader("Content-Type", "application/json");
    xhr.send(JSON.stringify({ method: method, args: Array.prototype.slice.call(args) }));
    return xhr.responseText;
  }

  window.AppBridge = new Proxy({}, {
    get: function (_target, prop) {
      return function () {
        return callSync(String(prop), arguments);
      };
    }
  });

  var es = new EventSource("/events");
  es.onmessage = function (ev) {
    try {
      var code = JSON.parse(ev.data);
      (0, eval)(code);
    } catch (e) {
      console.error("NF-VPN SSE eval error:", e);
    }
  };
})();
