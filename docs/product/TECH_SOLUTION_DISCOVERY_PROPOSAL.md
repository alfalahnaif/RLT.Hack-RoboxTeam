# Global Technology Solution Discovery

## Validation status

- **IMPLEMENTED:** Brave discovery, bounded candidate-page fetching, structured LLM planning/assessment, weighted offering ranking, source references/check times, and the locale-aware Solutions screen. Procurement mode remains available with its existing ranking.
- **TESTED LOCALLY:** Mocked API/provider tests and focused evidence/URL-safety regression tests, frontend tests, TypeScript, ESLint, production build and configuration-error smoke checks. Exact results and database blockers are recorded below.
- **LIVE-VALIDATED:** No live Brave/LLM or production validation was performed during this stabilization task. Provider credentials and the populated organizer database were unavailable. Earlier live-test statements are not evidence of this branch's current validation status.
- **FUTURE WORK:** Stronger independent vendor ownership verification, human evaluation of quote/criterion entailment across representative needs, editable intent before search, richer comparison controls, and persistent caching.

## Product definition

Global Technology Solution mode lets individuals, small businesses, technical teams, and enterprises describe a technology need and compare offerings with their providers. Software, cloud services, implementation partners, model providers, and industrial technology are in scope. There is no universal best company: fit depends on the need and the evidence available.

The global mode is separate from Procurement. Russian procurement records, OKPD2, awards, recency and historical supplier scores never contribute to technology-solution fit. Procurement remains accessible at `/ru/search` and `/en/search`. Solutions is reachable at `/en/solutions` and `/ru/solutions`; the Solutions screen currently uses English copy in both locales. The default locale is English and its landing page opens Solutions.

## Implemented pipeline and contract

```text
User need
  → structured LLM plan (up to 3 queries and 6 weighted criteria)
  → Brave search (global English by default; Russian queries for Russia-specific needs)
  → one candidate page per approximate registrable domain; skip obvious blog/article paths
  → bounded HTML reads (up to 8 attempts, stop after 5 usable pages)
  → LLM ratings with source IDs and exact source quotes
  → backend grounding checks, required-criterion filter, weighted ranking
  → offering/provider cards, fit, coverage, unknowns, source links/check times
```

`POST /api/v1/solution-discovery` accepts `query` (3–600 characters) and optional `limit` (1–20). It returns `query` and `results` containing URL, title, snippet, source, and `UNVERIFIED_SEARCH_HIT`. Search snippets are leads only; this endpoint does not assess or verify capabilities.

`POST /api/v1/solution-search` accepts **only `query`** (10–1000 characters). It returns `query`, `plan` (queries and weighted criteria), `candidates`, `pages_checked`, `sources`, `searched_at`, and `warnings`. Each candidate has provider, offering, URL, score, evidence coverage, ratings, eligibility, and missing requirements. Audience, region, preferences, and must-haves are currently expressed in query text rather than separate request fields.

The planner generates criteria and initial weights. English explicit `requiring`, `requires`, `must have`, and `must support` clauses are preserved as required criteria by a bounded parser; this is not exhaustive natural-language constraint recognition. Planning failure uses focused fallback queries and marks any resulting candidates `NEEDS_VERIFICATION` rather than claiming the original requirements were all checked. Assessment failure returns checked sources and warnings without a recommendation ranking.

## Evidence and ranking boundaries

- A nonempty quote must occur in a fetched page from the candidate's domain. Unknown page IDs, blank/invented quotes, cross-vendor citations and missing scores become unknown ratings. Brave position and snippets do not verify a claim.
- Required scores below 3/5 exclude a candidate; unknown required criteria remain `NEEDS_VERIFICATION`. Candidates with no grounded ratings are omitted from ranking. Only candidates whose required ratings pass can be `VERIFIED`.
- `VERIFIED` is an automated evidence/required-criteria label, not a human audit or independent guarantee of legal ownership, product truth, or semantic entailment. With no required criteria it means there is at least one grounded rating, not that every optional criterion is known.
- Provider/domain matching is a transliteration/name heuristic using the existing approximate registrable-domain helper. It does not navigate a vendor's site or establish global legal identity. A copied quote may still fail to support the entire criterion; the LLM is instructed against this, and human evaluation remains necessary.
- Fit is the weighted mean of known ratings, divided by 5 and scaled to 100. Evidence coverage is known criterion weight divided by total weight. Ranking puts verified eligibility first, then coverage, then fit. Unknowns never receive a fabricated score.
- UI priority changes reweight only the existing response, preserving ratings, source references, eligibility and missing requirements. They perform no new search and cannot restore excluded mismatches. Refreshing evidence requires a new search.
- Supplier names in Procurement come from the stored registry identity or existing curated sources. A name-only lookup inserts `NOT_ENRICHED`, leaves full enrichment available, and never promotes an existing Supplier 360 profile to complete.

## Bounded fetching and configuration

Candidate fetches allow HTTPS only, reject embedded credentials and local/private/loopback/link-local targets (including private DNS answers), validate every redirect, and pin the connection to a vetted IP. Original Host and TLS SNI/certificate verification are retained, and pooled TLS connections are not shared across different hostnames at the same IP. Proxy environment variables are ignored. Final redirected URLs are retained as source provenance. The existing bounds remain: 6-second HTTP operation timeout, at most 3 HTTP attempts including redirects, 500,000 response bytes, and 12,000 extracted text characters before the smaller assessment-input cap. The timeout is per HTTP operation, not a total search deadline. No authentication or access-control bypass is performed.

Server configuration:

| Variable | Use |
| --- | --- |
| `BRAVE_SEARCH_API_KEY` | Required for both endpoints |
| `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` | Default solution LLM; model defaults to `openai/gpt-oss-120b` and may incur paid usage |
| `SOLUTION_GROQ_ENABLED` | Default `0`; set `1` to enable configured Groq primary with OpenRouter fallback |
| `SOLUTION_LLM_API_KEY`, `SOLUTION_LLM_BASE_URL`, `SOLUTION_LLM_MODEL` | Optional primary OpenAI-compatible provider; Compose falls back to `OKPD2_LLM_*` values for compatibility |

A directly launched Python API uses `SOLUTION_LLM_*` for the optional primary. Missing Brave returns HTTP 503 `BRAVE_NOT_CONFIGURED`; missing solution LLM returns HTTP 503 `SOLUTION_LLM_NOT_CONFIGURED`. Keys are API-service configuration only, never frontend `NEXT_PUBLIC_*` settings. No live provider call is required for local contract tests.

## Local checks and remaining validation

Stabilization checks on 30 November 2026:

| Check | Result |
| --- | --- |
| Requested backend focused command | 65 passed, 19 failed; the failures require the missing canonical database |
| Requested backend regression command | 462 passed, 39 failed, 14 setup errors; database-backed checks are blocked by missing `DATABASE_URL`/historical data |
| Focused solution/name tests | All 65 pass within the requested focused run |
| Frontend | `npm ci`, 22 tests, TypeScript, ESLint and production build pass; build includes `/en/solutions` and `/ru/solutions` |
| Dependencies | Next.js and matching ESLint config updated to 16.4.6; compatible lockfile fixes yield zero npm audit findings |
| API smoke | Import/route registration and missing Brave/LLM configuration errors pass; health returns HTTP 200 with status `unavailable` without PostgreSQL |
| Live Brave/LLM | Not performed; no provider credentials configured |
| Review readiness | Blocked pending successful database-backed regressions; no production validation claimed |

Docker's daemon was unavailable. The Python 3.11 fallback used `backend/requirements.txt`, `backend/requirements-enrichment.txt`, `backend/requirements-semantic.txt` and the Dockerfile's Torch 2.5.1 pin, with `SEMANTIC_WARMUP=0` to avoid loading absent model weights. Historical database tests require the existing populated Supplier Radar PostgreSQL instance; source data and model weights are not bundled in Git. These tests were run unchanged, and their environment failures were not hidden or converted to skips.

Future quality evaluation should span several technology categories and audiences, verify full claim support and official ownership manually, and inspect required/unknown behavior. Procurement benchmark scores do not measure technology-solution quality.
