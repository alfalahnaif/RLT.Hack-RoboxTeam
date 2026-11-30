import type { SolutionSearchResponse } from "@/lib/api/client";

/** Reweight only the returned evidence; eligibility and unknown ratings stay unchanged. */
export function rankSolutions(result: SolutionSearchResponse, weights: Record<string, number>) {
  return result.candidates.map(candidate => {
    const known = candidate.ratings.filter(rating => rating.score !== null);
    const knownWeight = known.reduce((sum, rating) => sum + (weights[rating.criterion] ?? 1), 0);
    const totalWeight = result.plan.criteria.reduce((sum, criterion) => sum + (weights[criterion.name] ?? criterion.weight), 0);
    const score = knownWeight ? Math.round(known.reduce((sum, rating) => sum + (weights[rating.criterion] ?? 1) * (rating.score ?? 0), 0) / knownWeight / 5 * 100) : 0;
    return { ...candidate, score, evidence_coverage: totalWeight ? knownWeight / totalWeight : 0 };
  }).sort((a, b) => Number(a.eligibility !== "VERIFIED") - Number(b.eligibility !== "VERIFIED") || b.evidence_coverage - a.evidence_coverage || b.score - a.score);
}
