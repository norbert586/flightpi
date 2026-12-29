// FlightPi settings page. All data comes from window.api: demo-api.js has dummy data,
// pi-api.js talks to the real Pi.
//
// Text goes in with textContent, never innerHTML: WiFi names come from whoever is
// nearby, so they can't be trusted as HTML.

const $ = (id) => document.getElementById(id);
const PAGES = ["status", "wifi", "settings", "tools"];
let pin = null; // kept in memory only, so closing the page locks it again

function el(tag, text, props = {}) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  return Object.assign(node, props);
}

// ---------- messages and dialog ----------

let messageTimer;
function say(text) {
  $("message").textContent = text;
  $("message").hidden = false;
  clearTimeout(messageTimer);
  messageTimer = setTimeout(() => { $("message").hidden = true; }, 4000);
}

// Opens the shared dialog. Resolves true once `run` succeeds, or false on cancel.
// If `run` throws, the dialog stays open and shows the reason.
function ask({ title, text = "", label = null, type = "text", ok, run = async () => {} }) {
  const dialog = $("ask"), input = $("ask-input");
  $("ask-title").textContent = title;
  $("ask-text").textContent = text;
  $("ask-ok").textContent = ok;
  $("ask-label").textContent = label || "";
  $("ask-error").textContent = "";
  $("ask-field").hidden = !label;
  input.value = "";
  input.type = type;
  input.required = Boolean(label);
  input.inputMode = type === "tel" ? "numeric" : "text";

  return new Promise((done) => {
    let result = false;
    $("ask-form").onsubmit = async (event) => {
      event.preventDefault();
      $("ask-ok").disabled = true;
      try {
        await run(input.value);
        result = true;
        dialog.close();
      } catch (error) {
        if (error.code === "pin") pin = null;
        $("ask-error").textContent = error.message;
        $("ask-field").hidden = false;
      } finally {
        $("ask-ok").disabled = false;
      }
    };
    $("ask-cancel").onclick = () => dialog.close();
    dialog.onclose = () => done(result);
    dialog.showModal();
  });
}

async function unlock() {
  if (pin) return true;
  await api.showPin();
  return ask({
    title: "Enter PIN",
    text: "It's shown on the FlightPi screen." + (api.demo ? " Demo PIN: " + api.demoPin : ""),
    label: "PIN",
    type: "tel",
    ok: "Continue",
    run: async (value) => { await api.checkPin(value.trim()); pin = value.trim(); },
  });
}

// ---------- pages ----------

function ago(seconds) {
  if (seconds == null) return "time unknown";
  if (seconds < 60) return seconds + " sec ago";
  if (seconds < 3600) return Math.round(seconds / 60) + " min ago";
  return Math.round(seconds / 3600) + " hr ago";
}

function uptime(hours) {
  if (hours < 1) return "Less than an hour";
  const days = Math.floor(hours / 24);
  return (days ? days + " d " : "") + (hours % 24) + " hr";
}

async function showStatus() {
  const s = await api.getStatus();
  const f = s.flights;
  $("summary").textContent =
    s.notice ? s.notice
    : s.mode === "setup" ? "Not on WiFi yet. Pick a network on the WiFi page."
    : f.ok ? "Working normally."
    : "On WiFi, but flight data isn't coming in.";

  const rows = [
    ["Flight data", f.ok ? "OK" : f.error],
    ["Last plane", f.lastPlane ? f.lastPlane + ", " + ago(f.secondsAgo) : "None yet"],
    ["WiFi", s.wifi ? s.wifi.name + ", " + s.wifi.signal + "%" : "Not connected"],
    ["Temperature", s.tempC == null ? "Unknown" : Math.round(s.tempC * 9 / 5 + 32) + "°F (" + s.tempC + "°C)"],
    ["Memory", s.memoryUsedMb + " of " + s.memoryTotalMb + " MB"],
    ["Card space", s.cardUsedGb + " of " + s.cardTotalGb + " GB"],
    ["Running for", uptime(s.uptimeHours)],
    ["Version", s.version],
  ];
  $("status-list").replaceChildren(...rows.map(([name, value]) => {
    const row = el("div");
    row.append(el("dt", name), el("dd", value));
    return row;
  }));
}

async function showWifi(fresh = false) {
  const w = await api.getWifi(fresh);
  $("wifi-current").textContent = w.connected ? "Connected to " + w.connected + "." : "Not connected.";

  $("wifi-list").replaceChildren(...w.networks.map((n) => {
    const row = el("li");
    row.append(el("span", n.name + " (" + n.signal + "%" + (n.locked ? "" : ", open") + ")"));
    row.append(n.name === w.connected
      ? el("strong", "Connected")
      : el("button", "Join", {
          type: "button",
          ariaLabel: "Join " + n.name,
          onclick: () => join(n, w.saved.includes(n.name)),
        }));
    return row;
  }));

  $("wifi-saved").replaceChildren(...(w.saved.length ? w.saved : [null]).map((name) => {
    const row = el("li");
    if (name === null) { row.append(el("span", "None")); return row; }
    row.append(el("span", name));
    // Forgetting the network you're on would cut you off, so it isn't offered.
    row.append(name === w.connected
      ? el("span", "In use")
      : el("button", "Forget", { type: "button", ariaLabel: "Forget " + name, onclick: () => forget(name) }));
    return row;
  }));
}

async function join(network, isSaved) {
  if (!await unlock()) return;
  const needsPassword = network.locked && !isSaved;
  let result;
  const joined = await ask({
    title: "Join " + network.name + "?",
    text: "FlightPi will switch networks. Your phone needs to be on the same one to open this page again.",
    label: needsPassword ? "WiFi password" : null,
    type: "password",
    ok: "Join",
    run: async (password) => { result = await api.joinWifi(pin, network.name, password); },
  });
  if (!joined) return;
  if (result.pending) {
    // The Pi is leaving this network, so the page can't follow it.
    say("Switching to " + network.name + ". Watch the FlightPi screen.");
    return;
  }
  if (api.demo) $("demo-state").value = "ok";
  say("Connected to " + network.name + ".");
  await Promise.all([showWifi(), showStatus()]);
}

async function forget(name) {
  if (!await unlock()) return;
  const done = await ask({
    title: "Forget " + name + "?",
    text: "You'll need the password to join it again.",
    ok: "Forget",
    run: () => api.forgetWifi(pin, name),
  });
  if (!done) return;
  say("Forgot " + name + ".");
  await showWifi();
}

async function showSettings() {
  const s = await api.getSettings();
  $("brightness").value = s.brightness;
  $("brightness-out").textContent = s.brightness + "%";
  $("lat").value = s.lat ?? "";
  $("lon").value = s.lon ?? "";
}

function clearReport() {
  $("report").hidden = true;
  if ($("report-save").href) URL.revokeObjectURL($("report-save").href);
  $("report-save").removeAttribute("href");
}

const ACTIONS = {
  restart: { title: "Restart FlightPi?", text: "The screen goes blank for about a minute.", ok: "Restart", done: "Restarting." },
  update: { title: "Update FlightPi?", text: "It restarts when the update is done.", ok: "Update", done: "Updated." },
  rollback: { title: "Go back a version?", text: "Use this if an update broke something.", ok: "Go back", done: "Went back to the last working version." },
};

// ---------- wiring ----------

const LOADERS = { status: showStatus, wifi: () => showWifi(), settings: showSettings, tools: async () => {} };

// Wraps anything that talks to the Pi, so a failure is shown rather than swallowed.
const guard = (task) => async (...args) => {
  try { await task(...args); }
  catch (error) {
    if (error.code === "pin") pin = null;
    say(error.message || "Something went wrong.");
  }
};

const showPage = guard(async () => {
  const hash = location.hash.slice(1);
  const page = PAGES.includes(hash) ? hash : "status";
  for (const name of PAGES) $("page-" + name).hidden = name !== page;
  for (const link of document.querySelectorAll("nav a")) {
    if (link.hash === "#" + page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (page !== "status") await showStatus(); // keeps the summary line current
  await LOADERS[page]();
});

window.addEventListener("hashchange", showPage);

$("refresh").onclick = guard(async () => { await showStatus(); say("Status updated."); });
$("scan").onclick = guard(async () => { await showWifi(true); say("Scan finished."); });
$("brightness").oninput = () => { $("brightness-out").textContent = $("brightness").value + "%"; };

$("settings-form").onsubmit = guard(async (event) => {
  event.preventDefault();
  if (!await unlock()) return;
  await api.saveSettings(pin, {
    brightness: Number($("brightness").value),
    lat: Number($("lat").value),
    lon: Number($("lon").value),
  });
  say("Settings saved.");
});

$("make-report").onclick = guard(async () => {
  if (!await unlock()) return;
  const text = await api.getReport(pin);
  clearReport();
  $("report-text").textContent = text;
  $("report-save").href = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  $("report").hidden = false;
});

for (const button of document.querySelectorAll("[data-action]")) {
  button.onclick = guard(async () => {
    const action = ACTIONS[button.dataset.action];
    if (!await unlock()) return;
    let result;
    const done = await ask({ ...action, run: async () => { result = await api.runAction(pin, button.dataset.action); } });
    if (!done) return;
    say(result.message || action.done);
    if (api.demo) await showStatus();
  });
}

if (api.demo) {
  $("demo-bar").hidden = false;
  $("demo-state").onchange = () => {
    api.setDemoState($("demo-state").value);
    clearReport();
    showPage();
  };
}

showPage();
