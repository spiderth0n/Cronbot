(function () {
  "use strict";
  var STATUS_URL = "data/status.json";
  var REFRESH_MS = 60000;
  var STALE_MS = 3 * 3600 * 1000;
  var state = null;
  var filter = "all";
  var deferredInstall = null;

  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }
  function ago(iso) {
    if (!iso) return "never";
    var s = Math.max(0, (Date.now() - Date.parse(iso)) / 1000);
    if (s < 90) return "just now";
    if (s < 5400) return Math.round(s / 60) + " min ago";
    if (s < 129600) return Math.round(s / 3600) + " h ago";
    return Math.round(s / 86400) + " d ago";
  }
  function banner(msg) {
    var b = $("banner");
    b.hidden = !msg;
    b.textContent = msg || "";
  }
  function stat(label, value) {
    var d = el("div", "stat");
    d.appendChild(el("b", "", value));
    d.appendChild(el("span", "", label));
    return d;
  }
  function card(j) {
    var c = el("article", "card " + j.state);
    var head = el("div", "row");
    head.appendChild(el("h2", "", j.name));
    head.appendChild(el("span", "badge " + j.state, j.state));
    c.appendChild(head);
    c.appendChild(el("div", "meta", j.type + " · every " + j.every + " · " + ago(j.last_run) +
      (j.duration_ms != null ? " · " + j.duration_ms + " ms" : "")));
    if (j.url) c.appendChild(el("div", "meta", j.url));
    c.appendChild(el("p", "summary-text", j.summary));
    if (j.changed) c.appendChild(el("div", "changed", "Changed on last run"));
    if (j.consecutive_failures > 1) c.appendChild(el("div", "meta", j.consecutive_failures + " failures in a row"));
    var dots = el("div", "dots");
    dots.setAttribute("role", "img");
    dots.setAttribute("aria-label", "Recent runs, oldest first");
    (j.history || []).forEach(function (h) {
      var d = el("span", "dot" + (h.ok ? "" : " bad"));
      d.title = h.at + (h.ok ? " ok" : " failed");
      dots.appendChild(d);
    });
    c.appendChild(dots);
    return c;
  }
  function render() {
    var sum = $("summary"), list = $("jobs");
    sum.textContent = "";
    list.textContent = "";
    if (!state) { $("empty").hidden = false; return; }
    var t = state.totals || {};
    sum.appendChild(stat("Jobs", t.total || 0));
    sum.appendChild(stat("OK", t.ok || 0));
    sum.appendChild(stat("Failing", t.fail || 0));
    sum.appendChild(stat("Pending", t.pending || 0));
    var jobs = (state.jobs || []).filter(function (j) { return filter === "all" || j.state === filter; });
    jobs.forEach(function (j) { list.appendChild(card(j)); });
    $("empty").hidden = jobs.length > 0;
    var age = Date.now() - Date.parse(state.generated_at);
    $("updated").textContent = "Updated " + ago(state.generated_at);
    if (!navigator.onLine) banner("Offline: showing the last saved data.");
    else if (age > STALE_MS) banner("Data looks stale. Is the workflow running?");
    else banner("");
  }
  function load() {
    return fetch(STATUS_URL, { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
      .then(function (data) { state = data; render(); })
      .catch(function () {
        if (!state) $("updated").textContent = "No data yet";
        banner(navigator.onLine ? "Could not load status.json yet." : "Offline: showing the last saved data.");
        render();
      });
  }

  document.querySelectorAll(".filters button").forEach(function (b) {
    b.addEventListener("click", function () {
      filter = b.getAttribute("data-filter");
      document.querySelectorAll(".filters button").forEach(function (x) {
        x.setAttribute("aria-pressed", String(x === b));
      });
      render();
    });
  });
  $("refresh").addEventListener("click", load);
  window.addEventListener("online", load);
  window.addEventListener("offline", render);
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    deferredInstall = e;
    $("install").hidden = false;
  });
  $("install").addEventListener("click", function () {
    if (!deferredInstall) return;
    deferredInstall.prompt();
    deferredInstall = null;
    $("install").hidden = true;
  });
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("sw.js"); });
  }
  load();
  setInterval(load, REFRESH_MS);
})();
