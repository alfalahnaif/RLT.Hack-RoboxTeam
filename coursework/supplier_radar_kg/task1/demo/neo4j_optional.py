"""Optional explicit Neo4j 5 import and execution. Never imported by the app.

Install neo4j separately. An existing local Neo4j database and explicit credentials
are required. No connection was available during the CSV implementation.
"""
import argparse
import json
import os
from pathlib import Path

from data_loader import JSON_COLUMNS, TASK, canonical_json, load_graph
from query_engine import csv_bytes
import pandas as pd


def chunks(rows, size=1000):
    for offset in range(0, len(rows), size):
        yield rows[offset:offset + size]


def properties(row):
    return {key: canonical_json(value) if key in JSON_COLUMNS and value is not None else value
            for key, value in row.items()}


def run(uri, database, output_dir):
    from neo4j import GraphDatabase  # Optional dependency, deliberately not required by Streamlit.
    graph = load_graph()
    with GraphDatabase.driver(uri, auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])) as driver:
        driver.verify_connectivity()
        with driver.session(database=database) as session:
            for kind, frame in graph.nodes.items():
                session.run(f"CREATE CONSTRAINT task1_{kind}_id IF NOT EXISTS FOR (n:{kind}) REQUIRE n.node_id IS UNIQUE").consume()
                for batch in chunks([properties(row) for row in frame.to_dict("records")]):
                    session.run(f"UNWIND $rows AS row MERGE (n:{kind} {{node_id: row.node_id}}) SET n += row", rows=batch).consume()
            for kind, frame in graph.edges.items():
                start, end = graph.manifest["allowed_relationship_endpoints"][kind]
                for batch in chunks([properties(row) for row in frame.to_dict("records")]):
                    session.run(f"UNWIND $rows AS row MATCH (a:{start} {{node_id:row.source_id}}), (b:{end} {{node_id:row.target_id}}) "
                                f"MERGE (a)-[r:{kind} {{edge_id:row.edge_id}}]->(b) SET r += row", rows=batch).consume()
            output_dir.mkdir(parents=True, exist_ok=True)
            files = ["q1_suppliers_by_category.cypher", "q2_supplier_customer_category.cypher", "q3_repeated_supplier_evidence.cypher"]
            for number, name in enumerate(files, 1):
                query = (TASK / "queries" / name).read_text()
                rows = session.run(query, category=graph.manifest["selected_prefix"], supplier_id=None,
                                   customer_id=None, min_lots=1 if number == 1 else 2).data()
                frame = pd.DataFrame(rows)
                payload = csv_bytes(frame)
                expected = (TASK / "results" / f"q{number}_results.csv").read_bytes()
                if payload != expected:
                    raise ValueError(f"Q{number} Neo4j output differs from the verified CSV output")
                (output_dir / f"q{number}_neo4j_results.csv").write_bytes(payload)
            (output_dir / "execution.json").write_text(json.dumps({"cypher_execution": "executed and matched saved CSV bytes",
                "graph_sha256": graph.manifest["graph_sha256"]}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uri", required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    if TASK.resolve() in [args.output_dir.resolve(), *args.output_dir.resolve().parents]:
        parser.error("Use an output directory outside Task 1 to preserve verified CSV artifacts")
    run(args.uri, args.database, args.output_dir)
