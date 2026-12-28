// Dummy data so the page works without a Pi.
//
// app.js only ever talks to window.api. When the Pi side is ready, a second file
// with these same functions will call the real Pi, and index.html will load that
// one instead. Nothing in app.js should need to change.

(() => {
  const PIN = "1234";
  let state = "ok"; // "ok" | "limit" | "setup"

  let settings = { brightness: 80, lat: 42.2162, lon: -83.3554 }; // Detroit Metro Airport
  let connected = "HomeWiFi";
  let saved = ["HomeWiFi", "Phone hotspot"];
  let version = "2.0-demo";

  const networks = [
    { name: "HomeWiFi", signal: 78, locked: true },
    { name: "Neighbor 2G", signal: 41, locked: true },
    { name: "Coffee Shop Guest", signal: 22, locked: false },
  ];

  const later = (value) => new Promise((done) => setTimeout(() => done(structuredClone(value)), 250));
  const fail = (code, text) => new Promise((_, no) =>
    setTimeout(() => no(Object.assign(new Error(text), { code })), 250));
  const needPin = (pin) => pin === PIN;
  const badPin = () => fail("pin", "That PIN doesn't match.");

  function status() {
    const base = {
      mode: "normal",
      wifi: { name: connected, signal: 78 },
      flights: { ok: true, lastPlane: "DAL1234", secondsAgo: 12, error: null },
      tempC: 48, memoryUsedMb: 182, memoryTotalMb: 426,
      cardUsedGb: 6.1, cardTotalGb: 29.1, uptimeHours: 76, version,
    };
    if (state === "limit") {
      base.flights = { ok: false, lastPlane: "DAL1234", secondsAgo: 2460, error: "Too many requests (429)" };
    }
    if (state === "setup") {
      base.mode = "setup";
      base.wifi = null;
      base.flights = { ok: false, lastPlane: null, secondsAgo: null, error: "No internet" };
      base.uptimeHours = 0;
    }
    return base;
  }

  window.api = {
    demo: true,
    demoPin: PIN,
    setDemoState(next) {
      state = next;
      connected = next === "setup" ? null : connected || "HomeWiFi";
    },

    getStatus: () => later(status()),
    getWifi: () => later({ connected, networks, saved }),
    getSettings: () => later(settings),
    checkPin: (pin) => (needPin(pin) ? later(true) : badPin()),

    joinWifi(pin, name, password) {
      if (!needPin(pin)) return badPin();
      const network = networks.find((n) => n.name === name);
      if (network.locked && !saved.includes(name) && password.length < 8) {
        return fail("password", "WiFi passwords are at least 8 characters.");
      }
      connected = name;
      if (!saved.includes(name)) saved.push(name);
      state = "ok";
      return later(true);
    },
    forgetWifi(pin, name) {
      if (!needPin(pin)) return badPin();
      saved = saved.filter((n) => n !== name);
      return later(true);
    },
    saveSettings(pin, next) {
      if (!needPin(pin)) return badPin();
      settings = next;
      return later(true);
    },
    getReport(pin) {
      if (!needPin(pin)) return badPin();
      const s = status();
      return later([
        "FlightPi debug report (demo data)",
        "Version: " + s.version,
        "Mode: " + s.mode,
        "WiFi: " + (s.wifi ? "connected, signal " + s.wifi.signal + "%" : "not connected"),
        "Flight data: " + (s.flights.ok ? "ok" : s.flights.error),
        "Temperature: " + s.tempC + " C",
        "Memory: " + s.memoryUsedMb + " of " + s.memoryTotalMb + " MB",
        "Card: " + s.cardUsedGb + " of " + s.cardTotalGb + " GB",
        "",
        "Recent log",
        "07:14:02 app started",
        "07:14:09 wifi connected",
        "07:14:11 first plane shown",
      ].join("\n"));
    },
    runAction(pin, action) {
      if (!needPin(pin)) return badPin();
      if (action === "rollback") version = "1.9-demo";
      if (action === "update") version = "2.0-demo";
      return later(true);
    },
  };
})();
