import assert from "node:assert/strict";
import test from "node:test";
import { receiptOutcome } from "../ui/phileas_hoard/client/src/components/receipt-result.js";

test("receipt outcomes use confirmed quantities and preserve zero remaining in the movement currency", () => {
  const details = {
    applied: [{ line_id: "cable", quantity: 1.25, unit: "m" }],
    matched_minor: 7250,
    remaining_minor: 0,
  };
  const lines = [{ line_id: "cable", title: "QA cable", quantity: 2, unit: "m" }];
  const result = receiptOutcome(details, lines, 1000);
  assert.deepEqual(result, {
    applied: [{ ...details.applied[0], title: "QA cable" }],
    amounts: { matched: 7.25, remaining: 0 },
  });
  assert.deepEqual(receiptOutcome({}, lines, 1000), { applied: null, amounts: { matched: null, remaining: null } });
});
