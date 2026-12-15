// Q4. Not executed in this build. The Python tables are the recorded result.
// A supplier keeps the frozen Task 1 node. A shared role label does not merge evidence:
// each HAS_ROLE edge carries its own fact_id and passage.
MATCH (supplier:Supplier)
OPTIONAL MATCH (supplier)-[role:HAS_ROLE]->(label:SupplierRole)
OPTIONAL MATCH (passage:TextPassage)-[:SUPPORTS]->(claim:EvidenceClaim {fact_id: role.fact_id})
RETURN supplier.inn AS inn, label.role_label AS role_label, role.fact_state AS fact_state,
       claim.evidence_span AS evidence_span, claim.source_url AS source_url, role.review_status AS review_status
ORDER BY supplier.inn, role.fact_id;
