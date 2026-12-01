// Q1: equivalent to the verified CSV engine. NOT executed in this environment.
// Neo4j 5.x; import contract in README.md. All canonical scalar cells remain strings.
// Browser parameter commands (execute these separately before the query):
// :param category => '26.20';
// :param supplier_id => null;
// :param customer_id => null;
// :param min_lots => 1;
// Count history records only after removing item fan-out; never infer item delivery.
MATCH (s:Supplier)-[p:PARTICIPATED_IN]->(l:ProcurementLot)-[:CONTAINS]->(:ProcurementItem)-[:CLASSIFIED_AS]->(c:OKPD2Category)
WHERE (c.okpd2_code = $category OR c.okpd2_code STARTS WITH ($category + '.'))
  AND ($supplier_id IS NULL OR s.node_id = $supplier_id)
  AND ($customer_id IS NULL OR EXISTS {
    MATCH (customer:Customer)-[:PUBLISHED]->(l) WHERE customer.node_id = $customer_id
  })
WITH DISTINCT s, p, l
WITH s, collect(DISTINCT l) AS lots,
     count(DISTINCT l) AS distinct_lot_count,
     count(DISTINCT CASE WHEN p.is_winner = 'true' THEN l END) AS winning_lot_count,
     sum(CASE WHEN p.is_winner = 'false' THEN 1 ELSE 0 END) AS nonwinning_record_count
WHERE distinct_lot_count >= $min_lots
CALL {
  WITH lots
  UNWIND lots AS lot
  WITH DISTINCT lot.lot_id AS value ORDER BY value
  RETURN collect(value) AS lot_ids
}
CALL {
  WITH lots
  UNWIND lots AS lot
  WITH DISTINCT lot.publish_date AS value ORDER BY value
  RETURN collect(value) AS publication_dates
}
CALL {
  WITH lots
  UNWIND lots AS lot
  MATCH (lot)-[:CONTAINS]->(item:ProcurementItem)-[:CLASSIFIED_AS]->(category:OKPD2Category)
  WHERE (category.okpd2_code = $category OR category.okpd2_code STARTS WITH ($category + '.'))
    AND item.product_name_raw IS NOT NULL AND item.product_name_raw <> ''
  WITH DISTINCT item.product_name_raw AS value ORDER BY value
  RETURN collect(value)[0..3] AS example_products
}
CALL {
  WITH lots
  UNWIND lots AS lot
  MATCH (lot)-[:CONTAINS]->(:ProcurementItem)-[:CLASSIFIED_AS]->(category:OKPD2Category)
  WHERE (category.okpd2_code = $category OR category.okpd2_code STARTS WITH ($category + '.'))
  WITH DISTINCT category.okpd2_code AS value ORDER BY value
  RETURN collect(value) AS okpd2_codes
}
RETURN s.node_id AS supplier_id, s.inn AS supplier_inn, s.entity_type AS supplier_entity_type,
       distinct_lot_count, winning_lot_count, nonwinning_record_count,
       lot_ids, publication_dates, example_products, okpd2_codes
ORDER BY supplier_inn, supplier_id;
