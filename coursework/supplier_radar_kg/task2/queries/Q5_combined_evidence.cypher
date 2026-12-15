// Q5. Not executed in this build. Historical participation and web evidence are separate paths.
// A stated company role qualifies even when MAPPED_TO is absent.
// REFILLS_PRODUCT and SERVICES_PRODUCT are not product-supply evidence.
MATCH (supplier:Supplier)-[:PARTICIPATED_IN]->(:ProcurementLot)-[:CONTAINS]->(:ProcurementItem)-[:CLASSIFIED_AS]->(category:OKPD2Category)
WHERE category.okpd2_code STARTS WITH '26.20'
OPTIONAL MATCH (supplier)-[role:HAS_ROLE]->(:SupplierRole)
OPTIONAL MATCH (supplier)-[product:HAS_PRODUCT_EVIDENCE]->(concept:ProductConcept)
OPTIONAL MATCH (concept)-[mapped:MAPPED_TO]->(:OKPD2Category)
RETURN supplier.inn AS inn, count(DISTINCT category) > 0 AS historical_category,
       role.fact_state AS role_state, product.relation AS product_relation,
       product.relation_state AS relation_state, mapped.fact_state AS category_state
ORDER BY supplier.inn;
