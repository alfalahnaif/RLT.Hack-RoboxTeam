/** Procurement match scores are 0–1 fractions; technology fit uses its separate 0–100 scale. */
export function scoreBuckets(scores: (number | null | undefined)[]): number[] {
  const counts = [0, 0, 0, 0];
  for (const score of scores) {
    if (score === null || score === undefined || !Number.isFinite(score) || score < 0 || score > 1) continue;
    counts[Math.min(3, Math.floor(score * 4))] += 1;
  }
  return counts;
}

export function topScoredSuppliers<T extends { score: number }>(suppliers: T[], limit = 5): T[] {
  return [...suppliers].filter((supplier) => Number.isFinite(supplier.score))
    .sort((a, b) => b.score - a.score).slice(0, limit);
}

export function supplierLabel(companyName: string | null, inn: string, innLabel: string): string {
  return companyName?.trim() || `${innLabel} ${inn}`;
}
