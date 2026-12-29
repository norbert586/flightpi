// Talks to the real Pi. Same functions as demo-api.js.

(() => {
  let pass = null; // swapped for the PIN, and lost when the page closes

  async function call(path, body) {
    const options = { headers: {}, signal: AbortSignal.timeout(path === "/api/action" ? 240000 : 30000) };
    if (pass) options.headers["X-FlightPi-Pass"] = pass;
    if (body !== undefined) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    let response;
    try { response = await fetch(path, options); }
    catch { throw new Error("Can't reach the FlightPi. Is your phone on the same WiFi?"); }
    const isJson = (response.headers.get("Content-Type") || "").includes("json");
    const data = isJson ? await response.json() : await response.text();
    if (response.ok) return data;
    if (response.status === 401) pass = null;
    throw Object.assign(new Error((isJson && data.error) || "The FlightPi had a problem."), { code: isJson && data.code });
  }

  window.api = {
    demo: false,
    getStatus: () => call("/api/status"),
    getWifi: (fresh) => call("/api/wifi" + (fresh ? "?fresh=1" : "")),
    getSettings: () => call("/api/settings"),
    showPin: () => call("/api/pin/show", {}),
    async checkPin(pin) { pass = (await call("/api/pin/check", { pin })).token; return true; },
    joinWifi: (_, name, password) => call("/api/wifi/join", { name, password }),
    forgetWifi: (_, name) => call("/api/wifi/forget", { name }),
    saveSettings: (_, settings) => call("/api/settings", settings),
    getReport: () => call("/api/report"),
    runAction: (_, action) => call("/api/action", { action }),
  };
})();
