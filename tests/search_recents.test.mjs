import assert from "node:assert/strict";
import test from "node:test";
import { recentResults } from "../hermes_hoard/web/recent-results.js";

test("recent results persist, move to the front on reopening and clear", () => {
  const data = new Map();
  const storage = {
    getItem: (key) => data.get(key),
    setItem: (key, value) => data.set(key, value),
    removeItem: (key) => data.delete(key),
  };
  const rail = { title: "QA rail", kind: "trip", url: "/shipments/#/viaje/rail?from=search" };
  const parcel = { title: "QA parcel", kind: "shipment", url: "/shipments/#/envio/parcel?from=search" };
  const history = recentResults(storage);
  history.remember(rail);
  history.remember(parcel);

  const reopened = recentResults(storage);
  assert.deepEqual(reopened.list(), [parcel, rail]);
  reopened.remember(rail);
  assert.deepEqual(history.list(), [rail, parcel]);
  reopened.clear();
  assert.deepEqual(recentResults(storage).list(), []);
});
