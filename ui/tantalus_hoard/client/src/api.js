import { act } from "../../../shared/act.js";

const noNetwork = () => Object.assign(new Error(document.documentElement.lang === "en" ? "No network" : "Sin red"), { code: "network" });

// Thin fetch wrapper: JSON in/out. `{ error, code, hint }` bodies become exceptions that keep code and hint.
async function request(method, path, { params, body } = {}) {
  const url = new URL(path, window.location.origin);
  for (const [key, value] of Object.entries(params || {})) {
    if (value !== undefined && value !== null && value !== "") url.searchParams.set(key, value);
  }
  let response;
  try {
    response = await fetch(url, {
      method,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw noNetwork();
  }
  if (path.endsWith("/api/dashboard")) document.dispatchEvent(new CustomEvent("hermes-kept", { detail: { kept: Number(response.headers.get("X-Hermes-Kept")) || 0 } }));
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { error: text.slice(0, 300) };
  }
  if (response.status === 503 && data?.code === "network") throw noNetwork();
  if (!response.ok) {
    const error = new Error((data && data.error) || `Error ${response.status}`);
    error.code = data && data.code;
    error.hint = data && data.hint;
    error.status = response.status;
    throw error;
  }
  return data;
}

// Every write and most reads go through the same tool handlers the assistant uses.
const call = act("products", request);

export const api = {
  shipment: (name, args) => request("POST", "/shipments/api/ui/call", { body: { name, arguments: args } }),
  purchased: args => request("POST", "/api/purchases/shipment", { body: args }),
  modules: () => request("GET", "/api/modules"),
  health: () => request("GET", "/products/api/health"),
  status: () => request("GET", "/products/api/status"),
  dashboard: () => request("GET", "/products/api/dashboard"),
  visit: () => request("POST", "/products/api/dashboard/visit", { body: {} }),
  history: (id, limit = 300) => request("GET", `/products/api/targets/${encodeURIComponent(id)}/history`, { params: { limit } }),
  call,
};

// Message for a toast: the backend's error plus its hint.
export function errorText(error) {
  if (!error) return "";
  const base = error.message || String(error);
  return error.hint ? `${base} — ${error.hint}` : base;
}
