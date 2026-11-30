"use client";

import { useState, type FormEvent } from "react";
import { PageHeader } from "@/components/ui/page-header";
import { Link } from "@/i18n/navigation";
import { solutionSearch, type SolutionSearchResponse } from "@/lib/api/client";

export function SolutionsScreen() {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<SolutionSearchResponse | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [weights, setWeights] = useState<Record<string, number>>({});

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (query.trim().length < 10) return setError("Describe your need in at least 10 characters.");
    setError("");
    setResult(null);
    setLoading(true);
    try {
      const found = await solutionSearch(query.trim());
      setResult(found);
      setWeights(Object.fromEntries(found.plan.criteria.map(criterion => [criterion.name, criterion.weight])));
    }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Search failed. Please retry."); }
    finally { setLoading(false); }
  }

  const ranked = result ? result.candidates.map(candidate => {
    const known = candidate.ratings.filter(rating => rating.score !== null);
    const knownWeight = known.reduce((sum, rating) => sum + (weights[rating.criterion] ?? 1), 0);
    const totalWeight = result.plan.criteria.reduce((sum, criterion) => sum + (weights[criterion.name] ?? criterion.weight), 0);
    const score = knownWeight ? Math.round(known.reduce((sum, rating) => sum + (weights[rating.criterion] ?? 1) * (rating.score ?? 0), 0) / knownWeight / 5 * 100) : 0;
    return { ...candidate, score, evidence_coverage: totalWeight ? knownWeight / totalWeight : 0 };
  }).sort((a, b) => Number(a.eligibility !== "VERIFIED") - Number(b.eligibility !== "VERIFIED") || b.evidence_coverage - a.evidence_coverage || b.score - a.score) : [];

  return <>
    <PageHeader title="Find the right technology" description="Describe your need. We search current vendor pages and show what the evidence supports."
      actions={<Link href="/search" className="text-sm font-medium text-primary-700 underline">Procurement mode</Link>} />
    <div className="mx-auto max-w-4xl space-y-6">
      <form onSubmit={submit} className="space-y-4 rounded-xl border border-line bg-white p-5 shadow-card">
        <label htmlFor="solution-need" className="block text-sm font-semibold text-heading">What do you need?</label>
        <textarea id="solution-need" value={query} onChange={event => setQuery(event.target.value)} rows={4} maxLength={1000}
          placeholder="A customer support platform for a small business with Slack integration and multilingual responses"
          className="w-full rounded-lg border border-line px-4 py-3 text-base text-heading outline-none focus:border-primary-600" />
        <button type="submit" disabled={loading} className="rounded-lg bg-primary-700 px-5 py-2.5 font-semibold text-white disabled:opacity-60">
          {loading ? "Searching and checking sources…" : "Find solutions"}
        </button>
      </form>
      {error && <div role="alert" className="rounded-lg border border-red-300 bg-red-50 p-4 text-sm text-red-800">{error}</div>}
      {result && <section className="space-y-4" aria-live="polite">
        <div className="rounded-lg border border-line bg-white p-4 text-sm text-muted">
          Checked {result.pages_checked} pages on {new Date(result.searched_at).toLocaleString("en")}. Criteria: {result.plan.criteria.map(c => c.name).join(", ")}.
          {result.warnings.length > 0 && <p className="mt-2">{result.warnings.join(" ")}</p>}
        </div>
        {ranked.length > 0 && <div className="rounded-lg border border-line bg-white p-4">
          <h2 className="font-semibold text-heading">Adjust priorities</h2>
          <p className="mt-1 text-sm text-muted">Changing weights reranks these checked results without a new search.</p>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">{result.plan.criteria.map(criterion => <label key={criterion.name} className="text-sm text-heading">
            <span>{criterion.name}{criterion.required ? " (required)" : ""}: {weights[criterion.name] ?? criterion.weight}</span>
            <input type="range" min="1" max="5" step="1" value={weights[criterion.name] ?? criterion.weight}
              onChange={event => setWeights(current => ({ ...current, [criterion.name]: Number(event.target.value) }))}
              className="mt-1 block w-full" />
          </label>)}</div>
        </div>}
        {result.candidates.length === 0 && <div className="rounded-lg border border-line bg-white p-5">No evidence-backed recommendation is available for this search. {result.warnings.join(" ") || "Try a more specific need."}</div>}
        {result.candidates.length === 0 && result.sources.length > 0 && <div className="rounded-lg border border-line bg-white p-5"><h2 className="font-semibold">Pages checked</h2><ul className="mt-2 space-y-2 text-sm">{result.sources.map(source => <li key={source.id}><a href={source.url} target="_blank" rel="noopener noreferrer" className="text-primary-700 underline">{source.title || source.url}</a></li>)}</ul></div>}
        {ranked.map((candidate, index) => <article key={`${candidate.url}-${index}`} className="rounded-xl border border-line bg-white p-5 shadow-card">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div><h2 className="text-lg font-semibold text-heading">{candidate.offering}</h2><p className="text-sm text-muted">{candidate.provider}</p>
              {candidate.eligibility === "NEEDS_VERIFICATION" && <p className="mt-2 text-sm font-medium text-amber-700">Needs verification: {candidate.missing_requirements.join(", ")}</p>}</div>
            <div className="text-right text-sm"><strong className="text-primary-700">{candidate.score}/100 assessed fit</strong><br />Evidence coverage {Math.round(candidate.evidence_coverage * 100)}%</div>
          </div>
          <ul className="mt-4 space-y-2 text-sm text-heading">{candidate.ratings.map(rating => <li key={rating.criterion}>
            <strong>{rating.criterion}:</strong> {rating.score === null ? "Unknown" : `${rating.score}/5`}
            {rating.quote && <blockquote className="mt-1 border-l-2 border-primary-200 pl-3 text-muted">“{rating.quote}” {result.sources.find(source => source.id === rating.page_id) && <a href={result.sources.find(source => source.id === rating.page_id)?.url} target="_blank" rel="noopener noreferrer" className="text-primary-700 underline">Source</a>}</blockquote>}
          </li>)}</ul>
          <a href={candidate.url} target="_blank" rel="noopener noreferrer" className="mt-4 inline-block text-sm font-medium text-primary-700 underline">View source page</a>
        </article>)}
      </section>}
    </div>
  </>;
}
