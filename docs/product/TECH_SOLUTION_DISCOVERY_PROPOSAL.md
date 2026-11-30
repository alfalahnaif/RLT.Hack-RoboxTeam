# Global Technology Solution Discovery

**Status:** Product and implementation proposal updated from the professor's direction and the owner's decisions on 12 November 2026. Brave discovery, bounded page reading, evidence-constrained LLM assessment, and an English search/results screen are implemented. Further validation and richer comparison controls remain future work.

## Product definition

An English-language assistant for individuals, small businesses, technical teams, and enterprises worldwide. A user describes a technology need. The system searches the live web through **Brave Search API**, identifies relevant companies and offerings, checks claims against official vendor pages, and uses an **LLM to analyze, filter, and compare candidates against evidence and user criteria**. It explains each recommendation with sources and check dates.

AI is one of many technology domains. The user may need software, a cloud platform, a managed service, an implementation partner, a model provider, or another technology solution. The ranked unit is the **offering for this need**, with its provider attached. “Best company” requires a use case and criteria; there is no universal winner.

The existing procurement experience remains available as an **additional mode**. Its Russian procurement data, OKPD2 classification, and historical-supplier scoring do not determine rankings in the global technology mode.

## Decisions

| Topic | Decision |
| --- | --- |
| Discovery | Search the live internet per request via Brave Search API. No preloaded company dataset or curated catalog is required. |
| Evidence | Fetch official company product, documentation, pricing, security, and support pages. A search snippet is a discovery lead, not verified evidence. |
| Language and market | English interface and search queries; worldwide search without Russia-only filters. Region is a user constraint when requested. |
| Users | Individuals, small businesses, technical teams, and enterprises. Organization scale affects criteria and ranking. |
| LLM | Parse the need, expand search terms, extract source-backed claims, evaluate candidates against a rubric, and write the answer. Validate its structured output and evidence references before display. |
| Procurement | Keep as a separately labeled additional mode with its current API and data. |

## User journey

1. Enter a natural-language need, for example: “Find a support platform for a small team that needs English and Arabic responses, Slack integration, and a modest budget.”
2. Parse intent into use case, solution type, audience scale, mandatory constraints, preferences, keywords, and unknowns. Show the interpretation for correction.
3. Generate several focused English search queries. Brave returns candidate pages across the global web.
4. Deduplicate companies, domains, and offerings. Fetch candidate official pages and verify that each page belongs to the identified provider and supports the claimed offering.
5. Extract atomic claims with source URL, page title, quoted supporting passage or document location, and check time. Missing or inaccessible information remains **unknown**.
6. The LLM checks mandatory constraints and rates each remaining candidate on category-specific criteria **using only the verified evidence**. The backend validates claim references, allowed scores, and required fields, then computes a reproducible weighted total from those criterion ratings.
7. Show 3–5 options with strengths, limitations, criterion contributions, evidence coverage, and links. Changing weights reranks the same verified set; a new search refreshes the evidence.

For “What is the best AI company?”, ask what the user wants to accomplish or show clearly labeled exploratory categories (models, developer platforms, consulting, infrastructure). Do not assert a universal winner.

## Live pipeline

```text
English user need
  → LLM structured intent + schema validation
  → keyword and query generation
  → Brave Search API (global)
  → company/offering deduplication
  → official-page fetch + provider identity checks
  → LLM claim extraction with source references
  → LLM criterion assessment constrained to verified claims
  → backend validation, mandatory filters, weighted ranking
  → source-grounded answer and comparison
```

Proposed endpoint: `POST /api/v1/solution-search`, separate from `POST /api/v1/supplier-search`. Request: `query`, optional `audience`, `required`, `preferred`, `weights`, `region`, `limit`. Response: `parsed_need`, `search_queries`, `results`, `criteria`, `evidence`, `unknowns`, `warnings`, `searched_at`. Each result names an offering and its provider, not merely a company.

The first release may keep evidence in the response and a short-lived request cache. A persistent company dataset is not a prerequisite. Any cache exists for latency and API use, with check times and explicit refresh, not as the authority on current facts.

## Verification and ranking rules

- Brave result position and LLM familiarity do not verify a capability. A claim needs an accessible official page that actually supports it.
- Official ownership is checked through the domain, navigation from the vendor site, and consistency of provider and offering names. A plausible domain or snippet alone is insufficient.
- Claims are atomic: “supports SSO” and “offers an EU data region” need separate evidence. Pricing includes its plan and check date when available.
- Mandatory criteria have three states: **verified match**, **verified mismatch**, **unknown**. A mismatch excludes a candidate; unknown cannot silently pass as a match.
- The LLM evaluates each criterion from supplied evidence IDs and returns a structured rating plus cited IDs. The backend rejects unknown IDs, unsupported assertions, invalid ranges, and missing mandatory decisions. Backend calculation applies the user weights to accepted ratings; it shows the values and contributions.
- Report fit score and evidence coverage separately. A high fit score with thin evidence is clearly provisional. The answer omits unsupported facts.
- Page fetches are bounded by time and size, block local/private network targets, respect site access rules, and handle failed sources without fabricating results.

## Current repository capabilities and gaps

| Existing component | Reuse and required change |
| --- | --- |
| `backend/app/enrichment/discovery.py` Brave adapter | Reuse its official API request and hit parser. Its present query builder starts from a known Russian legal entity and forces `country=RU`, `search_lang=ru`; add a separate general English/global search interface. |
| `backend/app/enrichment/providers.py` HTTP fetcher | Reuse bounded fetching and source-error handling, with URL safety for arbitrary search hits. Current company identity checks depend on Russian INN/OGRN and cannot verify global vendors. |
| `backend/app/search/llm_verifier.py` OpenAI-compatible provider | Reuse the transport pattern and environment-based credentials. Its prompt and schema are specific to closed-world OKPD2 verification; add separate tasks for intent, claims, and rubric-based assessment. |
| Frontend result and comparison patterns | Reuse interactions with a new domain model and English copy. Link Procurement mode separately. |
| Procurement ranking | Keep for procurement only. Awards, lot recency, and OKPD2 are not evidence of technology-solution fit. |

**Configuration:** `.env.example` documents `BRAVE_SEARCH_API_KEY`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, and `SOLUTION_GROQ_ENABLED`. Docker Compose passes them to the API service. Brave provides web discovery. The current local setting `SOLUTION_GROQ_ENABLED=0` pauses Groq for this mode, so OpenRouter is the only active LLM; the Groq key and code remain intact. `openai/gpt-oss-120b` is selected after a successful live planning and assessment test; it uses paid OpenRouter credits. If the LLM fails, the API returns checked source pages with a warning and no claimed recommendation ranking. `POST /api/v1/solution-discovery` returns explicitly unverified search leads.

## First release and quality check

1. Add general Brave queries in English/global mode, with a clear configuration error when the credential is absent.
2. Add LLM structured intent parsing and query generation with schema validation and a fallback for provider failure.
3. Fetch official pages and extract claim-level evidence with check times.
4. Add evidence-constrained LLM assessment, backend validation, mandatory filters, and explainable weighted ranking.
5. Add English technology search, results, and comparison screens; expose Procurement as an extra mode.
6. Evaluate representative questions across several technology categories and the four audience types. Check relevance, correctness of cited claims, mandatory-constraint handling, and reranking. Existing OKPD2 metrics do not measure this mode.

**Demo:** A small business asks for a multilingual support platform within a budget. The system shows the parsed need, searches live, checks candidate capabilities on official pages, and explains why the top options differ. Changing privacy or integration priority reranks the candidates. A second question about an enterprise AI document assistant demonstrates another technology category and audience.
