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
let network = false, stumbles = new Set(), answers = {};
globalThis.fetch = async (path, { body }) => {
  if (!network) throw new TypeError("no network");
  const { name, arguments: args } = JSON.parse(body);
  await new Promise((resolve) => setTimeout(resolve, 5));
  if (stumbles.delete(args.shipment)) throw new TypeError("the signal went for a moment");
  if (answers[args.shipment]) return new Response(JSON.stringify({ error: answers[args.shipment] === 409 ? "module_disabled" : "That parcel is not here" }), { status: answers[args.shipment] });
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

test("what the app refuses later is told, and what fails for a day lets the rest go", async () => {
  const box = await import("../hermes_hoard/web/outbox.js?refused"), told = [];
  page.addEventListener("hermes-outbox-refused", (e) => told.push(...e.detail.refused));
  seen.length = 0; network = false;
  for (const shipment of ["gone", "broken", "fine"]) await box.tool("shipments", "shipment_received", { shipment });
  network = true;
  answers = { gone: 404, broken: 500 };
  await box.flush();
  assert.deepEqual(told, [{ name: "shipment_received", why: "That parcel is not here" }]);
  assert.equal(box.waiting(), 2, "a server that stumbles gets another chance, in order");
  kept.set("hermes-outbox", JSON.stringify(JSON.parse(kept.get("hermes-outbox")).map((x) => ({ ...x, ts: x.ts - 2 * 86400000 }))));
  await box.flush();
  assert.equal(box.waiting(), 0);
  assert.equal(told.length, 2);
  assert.deepEqual(seen, ["fine"]);

  answers = { off: 409 };                               // the parcels are turned off: it waits until they are on
  network = false;
  await box.tool("shipments", "shipment_received", { shipment: "off" });
  network = true;
  await box.flush();
  assert.equal(box.waiting(), 1);
  answers = {};
  await box.flush();
  assert.deepEqual([box.waiting(), told.length, seen], [0, 2, ["fine", "off"]]);
});
