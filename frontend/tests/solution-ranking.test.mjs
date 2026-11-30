import assert from "node:assert/strict";
import { test } from "node:test";
import { rankSolutions } from "../src/features/solutions/ranking.ts";

const candidate = (provider, scores, eligibility = "VERIFIED") => ({
  provider, offering: provider, url: `https://${provider}.example`, score: 0, evidence_coverage: 0,
  ratings: scores.map((score, i) => ({ criterion: ["Fit", "Price"][i], score, quote: score === null ? null : "source quote", page_id: score === null ? null : "p1" })),
  eligibility, missing_requirements: eligibility === "VERIFIED" ? [] : ["Price"],
});

test("priority changes rerank only existing candidates without altering evidence or eligibility", () => {
  const result = {
    plan: { criteria: [{ name: "Fit", weight: 1 }, { name: "Price", weight: 1 }] },
    candidates: [candidate("alpha", [5, 1]), candidate("beta", [2, 5]), candidate("review", [5, null], "NEEDS_VERIFICATION")],
  };
  const original = structuredClone(result);
  assert.deepEqual(rankSolutions(result, { Fit: 5, Price: 1 }).map(c => c.provider), ["alpha", "beta", "review"]);
  const repriced = rankSolutions(result, { Fit: 1, Price: 5 });
  assert.deepEqual(repriced.map(c => c.provider), ["beta", "alpha", "review"]);
  assert.deepEqual(result, original);
  assert.equal(repriced[2].eligibility, "NEEDS_VERIFICATION");
  assert.equal(repriced[2].ratings[1].score, null);
  assert.deepEqual(repriced[2].missing_requirements, ["Price"]);
  assert.equal(repriced[2].evidence_coverage, 1 / 6);
  assert.deepEqual(new Set(repriced.map(c => c.url)), new Set(result.candidates.map(c => c.url)));
});
