// Actions taken without a network wait here and go out, in order, when it comes back. Only actions that can be repeated
// safely are queued: marking a parcel received twice leaves it received.
const KEY = "hermes-outbox";
const DAY = 86400000;
const SAFE = new Set(["shipment_received", "shipment_reopen", "shipment_waiting", "checkin_done", "events_mark_seen", "trip_preparation_set"]);

const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch { return []; } };
function write(items) {
  try { localStorage.setItem(KEY, JSON.stringify(items)); } catch { /* without storage the action simply fails */ }
  document.dispatchEvent(new CustomEvent("hermes-outbox", { detail: { waiting: items.length } }));
}
export const waiting = () => read().length;
// Whether this action, for the same thing, is still in the list: its button says so instead of offering it again.
export const isWaiting = (match) => read().some(({ name, body }) => match(name, body.arguments || body));
export const canWait = (name) => SAFE.has(name);

export class Failed extends Error {
  constructor(message, status, { hint, code } = {}) { super(message); Object.assign(this, { status, hint, code }); }
}

async function post(path, body) {
  let response;
  try {
    response = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Hoard-Request": "1" }, body: JSON.stringify(body) });
  } catch { throw new Failed("network", 0); }
  const data = await response.json().catch(() => ({}));
  if (response.status === 503 && data.code === "network") throw new Failed("network", 0);
  if (!response.ok) {
    const said = typeof data.detail === "string" ? data.detail : data.error;
    throw new Failed(said || "Error " + response.status, response.status, data);
  }
  return data;
}

// `path` receives `body`; `name` says which action it is. Resolves {queued: true} when it is kept for later.
export async function send(name, path, body) {
  if (read().length && SAFE.has(name)) await flush();
  try { return await post(path, body); } catch (error) {
    if (error.status !== 0 || !SAFE.has(name)) throw error;
    write([...read(), { id: Date.now().toString(36) + Math.random().toString(36).slice(2), name, path, body, ts: Date.now() }]);
    return { queued: true };
  }
}

export const tool = (module, name, args) => send(name, `/${module}/api/ui/call`, { name, arguments: args });

async function drain() {
  let sent = 0;
  const refused = [];
  for (let items = read(); items.length; items = read()) {
    const [first] = items;
    try { await post(first.path, first.body); sent += 1; } catch (error) {
      const later = error.status >= 500 || error.message === "module_disabled";                    // it may come back, or be turned on again
      if (error.status === 0 || (later && Date.now() - first.ts < DAY)) break;                     // still no network: keep the order
      refused.push({ name: first.name, why: error.message });       // it will never go through: whoever did it has to know
    }
    write(read().filter((item) => item.id !== first.id));        // that one, whatever another window has sent meanwhile
  }
  if (sent) document.dispatchEvent(new CustomEvent("hermes-outbox-sent", { detail: { sent } }));
  if (refused.length) document.dispatchEvent(new CustomEvent("hermes-outbox-refused", { detail: { refused } }));
  return sent;
}

// The network comes back for every open window at once: they share the list, so they take turns where the browser lets them.
let busy = null;
export function flush() {
  busy ||= (globalThis.navigator?.locks ? navigator.locks.request("hermes-outbox", drain) : drain()).finally(() => { busy = null; });
  return busy;
}

if (globalThis.document) {
  addEventListener("online", () => void flush());
  document.addEventListener("visibilitychange", () => { if (!document.hidden && waiting()) void flush(); });
  if (waiting()) void flush();
}
