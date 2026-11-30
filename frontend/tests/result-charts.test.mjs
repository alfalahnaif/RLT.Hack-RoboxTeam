import assert from "node:assert/strict";
import { test } from "node:test";
import { scoreBuckets, supplierLabel, topScoredSuppliers } from "../src/features/results/chart-data.ts";

test("score buckets put boundary scores in one interval and omit unavailable values", () => {
  assert.deepEqual(scoreBuckets([0, 0.249, 0.25, 0.5, 0.749, 0.75, 1, null, NaN]), [2, 1, 2, 2]);
});

test("top scored suppliers are sorted without changing the API order", () => {
  const suppliers = [
    { supplier_id: "a", score: 0.4 },
    { supplier_id: "b", score: 0.9 },
    { supplier_id: "c", score: 0.7 },
  ];
  assert.deepEqual(topScoredSuppliers(suppliers, 2).map((s) => s.supplier_id), ["b", "c"]);
  assert.deepEqual(suppliers.map((s) => s.supplier_id), ["a", "b", "c"]);
});

test("an unnamed supplier is identified by INN rather than a repeated generic placeholder", () => {
  assert.equal(supplierLabel("ООО Проверенное", "1234567890", "INN"), "ООО Проверенное");
  assert.equal(supplierLabel(null, "1234567890", "INN"), "INN 1234567890");
  assert.equal(supplierLabel("  ", "1234567890", "ИНН"), "ИНН 1234567890");
});
