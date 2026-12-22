import assert from "node:assert/strict";
import test from "node:test";

// Two windows of Hermes: each loads its own copy of the module and both share what the browser stores.
const kept = new Map();
const page = new EventTarget();
Object.defineProperty(page, "hidden", { value: false });
globalThis.document = page;
globalThis.addEventListener = page.addEventListener.bind(page);
globalThis.localStorage = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => void kept.set(k, v) };
const seen = [];
let network = false, stumbles = new Set();
globalThis.fetch = async (path, { body }) => {
  if (!network) throw new TypeError("no network");
  const { name, arguments: args } = JSON.parse(body);
  await new Promise((resolve) => setTimeout(resolve, 5));
  if (stumbles.delete(args.shipment)) throw new TypeError("the signal went for a moment");
  seen.push(args.shipment);
  return new Response(JSON.stringify({ ok: true, name }), { status: 200 });
};
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function leaveThreeAndComeBack(tag, shaky = false) {
  const [a, b] = [await import(`../hermes_hoard/web/outbox.js?${tag}-a`), await import(`../hermes_hoard/web/outbox.js?${tag}-b`)];
  seen.length = 0; network = false;
  for (const shipment of ["one", "two", "three"]) assert.deepEqual(await a.tool("shipments", "shipment_received", { shipment }), { queued: true });
  assert.equal(b.waiting(), 3);
  network = true;
  stumbles = new Set(shaky ? ["two"] : []);
  page.dispatchEvent(new Event("online"));             // both windows hear it
  await wait(120);
  page.dispatchEvent(new Event("online"));
  await wait(120);
  assert.equal(a.waiting(), 0);
  assert.deepEqual([...new Set(seen)].sort(), ["one", "three", "two"], "every action goes out");
}

test("two windows that get the network back at once send everything", async () => {
  await leaveThreeAndComeBack("locks");
  if (globalThis.navigator?.locks) assert.equal(seen.length, 3, "and only once");
});

test("also where the browser cannot make them take turns", async () => {
  const own = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", { value: {}, configurable: true });
  try { await leaveThreeAndComeBack("free"); await leaveThreeAndComeBack("shaky", true); } finally { if (own) Object.defineProperty(globalThis, "navigator", own); }
});
