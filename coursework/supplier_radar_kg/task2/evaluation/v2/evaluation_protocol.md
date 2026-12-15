# Evaluation protocol

This protocol is fixed before human labels are revealed. Scores are not calculated while any held-out passage remains `unannotated`.

## What the three methods actually do

Method A is the existing baseline. Role and product spans come from the original surface patterns. Category lookup calls `lexical_hits`, which lemmatizes the first token of the mention and matches official title lemmas. It does not use historical procurement phrases, fuzzy acceptance, or E5. It is not a morphology-free exact-string matcher.

Method B is the existing morphology, context, and fuzzy implementation. It also unions historical procurement phrases into the candidate codes. An extra lemmatized “поставка … оборудования” pattern can add a general-supplier role. When no lexical code remains, a fuzzy official-title score of at least 90 with a margin of at least 8 can accept a category before any embedding is consulted.

Method C adds `intfloat/multilingual-e5-small` at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3` on top of the Method B mention rules. It does not use a separate Transformer mention detector. Product spans are the same morphology-based spans as Method B. A fuzzy acceptance can still return before the E5 threshold when there is no lexical candidate. Where lexical candidates exist, acceptance also requires cosine at least 0.78 and either a unique supported candidate or a margin of at least 0.03. A higher acceptance count is not treated as higher accuracy.

Method B versus Method C is the comparison that isolates the embedding step. Method A versus Method C also changes morphology, historical phrases, context, and fuzzy matching. Those changes are not attributed to the Transformer alone.

No replacement baseline is added in this gate. A stricter exact-match comparator would be a new pre-specified experiment and would need a new evaluation set after these labels are revealed.

## Tasks

Primary aggregate is micro-averaged.

Precision is TP / (TP + FP). Recall is TP / (TP + FN). F1 is 2 × precision × recall / (precision + recall). If a denominator is zero, or both precision and recall are zero, the metric is undefined. It is not replaced with 1.

Abstention does not remove a gold-positive case. A gold fact that the method does not predict is a false negative. A completed passage with zero relevant facts makes every positive prediction on that passage a false positive.

- Supplier role: match `(passage_id, role label)`. More than one role may be correct.
- Product mention: primary match is the exact span `(passage_id, start, end, label)`. Normalized-concept match is reported separately.
- Supplier-product relation: match `(passage_id, start, end, relation)`. Service, refill, and compatibility mentions stay distinct from sale and supply.
- Product normalization: match the human normalized concept, separately from the span.
- OKPD2: primary match is the exact code. A broader predicted code is not an exact match to a narrower reference code. Hierarchical agreement is a separate count. Accepted, incorrect, ambiguous, and abstaining outcomes stay separate.
- Supplier identity: the corpus already knows which verified website belongs to which supplier. Passage text does not provide an independent company-name matching test. Product-to-category links do not validate company-name entity resolution.

## Limits that apply even after scoring

Both the development and evaluation passages come from the same two verified suppliers. A result does not show generalization to an unseen supplier. Eight Top 10 suppliers have no verified website and stay unresolved.

## Method fairness record

The prediction files in this directory were produced by the frozen functions. They were hashed before gold labels existed. The Gate 6B held-out product and category files were not overwritten. Method C is compared with those locked files. A mismatch blocks comparative scoring and is not repaired by changing a threshold.
