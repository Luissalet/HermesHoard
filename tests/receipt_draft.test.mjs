import assert from "node:assert/strict";
import test from "node:test";
import { fillMissingQuantities } from "../ui/phileas_hoard/client/src/components/receipt-draft.js";

test("filling a receipt leaves entered amounts alone and fills only incomplete lines", () => {
  const lines = [
    { line_id: "flour", pending: 2.25 },
    { line_id: "salt", pending: 0.125 },
    { line_id: "jars", pending: 3 },
    { line_id: "cable", pending: 0 },
  ];
  const draft = { flour: "1.25", salt: "", jars: "0" };
  assert.deepEqual(fillMissingQuantities(lines, draft), { flour: "1.25", salt: "0.125", jars: "0" });
  assert.equal(draft.salt, "");
});
