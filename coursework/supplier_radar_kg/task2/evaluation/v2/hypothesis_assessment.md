# Hypothesis assessment — Gate 8A

Scientific scores are not available. Human gold labels have not been supplied. Status: `AWAITING_HUMAN_ANNOTATION`.

## H1 — Explainability

The Task 1 graph can trace a supplier or customer through a procurement lot, an item, and an OKPD2 category. The Gate 7 layer adds supplier-role, product-concept, evidence-claim, text-passage, and source-URL records for the two verified websites.

The structural audit checks that each `SUPPORTS` edge points at the evidence-claim node for its `fact_id`, that the claim supplier matches the edge supplier, and that shared role and product nodes do not drop the supplier identity carried on the edge. The one accepted category edge is an inferred `MENTIONS_PRODUCT` link to `26.20.16.123`. It is not stored as a stated sale or as a website-printed code.

This audit describes traceability in the graph. It is not a human study of whether people find the graph easier to explain. H1 is not confirmed as a user-level result.

## H2 — Entity matching

Method A, Method B, and Method C predictions are frozen. They have not been compared with human labels. Higher acceptance counts from earlier development runs are not accuracy. H2 is insufficient to assess until the same 87 passages have completed human annotations. The comparison will separate Method B from Method C so the embedding increment is not confused with morphology, historical phrases, or fuzzy matching.

The experiment does not test company-name matching against an unseen supplier. Both splits contain the same two website operators.

## H3 — Website knowledge

Q4 and Q5 answer questions that the procurement tables do not contain: a stated general-supplier role and a current product or service relation from a verified page. Two of the ten suppliers have a verified website and qualify for Q5. Eight remain unresolved because no verified website was admitted. The accepted category link is inferred from a compatibility mention.

This shows that the enriched queries can return information the historical records do not store. It does not measure extraction accuracy, and the two websites are not the supplier market.
