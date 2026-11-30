# Supplier Radar Knowledge Graph

Individual coursework project by Marwan M. Al-Falah.

The project extends Supplier Radar with a reproducible Knowledge Graph built from Russian procurement data.

## Task 1

Task 1 uses structured historical procurement records only:

- Supplier
- Customer
- ProcurementLot
- ProcurementItem
- OKPD2Category

The pipeline will:

1. select and freeze a reproducible OKPD2 subset;
2. export structured records;
3. build the graph;
4. validate graph quality;
5. import/export Neo4j artifacts;
6. run the three planned questions;
7. save query results;
8. manually verify a sample of graph facts.

Task 2 will later extend the same graph with verified website text evidence.
