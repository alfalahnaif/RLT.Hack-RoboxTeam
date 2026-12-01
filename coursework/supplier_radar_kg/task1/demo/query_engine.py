"""Deterministic, lot-level answers over the four actual graph relationships."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

try:
    from .data_loader import TASK, GraphData, canonical_json, display_frame, load_graph, sha256
except ImportError:  # Direct CLI execution from any working directory.
    from data_loader import TASK, GraphData, canonical_json, display_frame, load_graph, sha256

Q1_COLUMNS = ["supplier_id", "supplier_inn", "supplier_entity_type", "distinct_lot_count", "winning_lot_count",
    "nonwinning_record_count", "lot_ids", "publication_dates", "example_products", "okpd2_codes"]
Q2_COLUMNS = ["supplier_id", "supplier_inn", "supplier_entity_type", "customer_id", "customer_inn", "okpd2_branch",
    "distinct_lot_count", "winning_lot_count", "nonwinning_record_count", "lot_ids", "publication_dates",
    "example_products", "okpd2_codes"]


def sorted_values(values):
    return sorted({v for v in values if v is not None and v != ""})


class QueryEngine:
    def __init__(self, graph: GraphData):
        self.graph = graph
        nodes, edges = graph.nodes, graph.edges
        # Membership comes from CONTAINS and CLASSIFIED_AS, not an inferred supply edge.
        contains = edges["CONTAINS"][["source_id", "target_id"]].rename(
            columns={"source_id": "lot_node_id", "target_id": "item_node_id"})
        classified = edges["CLASSIFIED_AS"][["source_id", "target_id"]].rename(
            columns={"source_id": "item_node_id", "target_id": "category_node_id"})
        items = nodes["ProcurementItem"][["node_id", "product_name_raw"]].rename(columns={"node_id": "item_node_id"})
        categories = nodes["OKPD2Category"][["node_id", "okpd2_code", "okpd2_group"]].rename(columns={"node_id": "category_node_id"})
        self.items = contains.merge(classified, on="item_node_id", validate="one_to_one").merge(
            items, on="item_node_id", validate="one_to_one").merge(categories, on="category_node_id", validate="many_to_one")
        self.lots = nodes["ProcurementLot"].set_index("node_id", drop=False)
        self.suppliers = nodes["Supplier"].set_index("node_id", drop=False)
        self.customers = nodes["Customer"].set_index("node_id", drop=False)
        self.history = edges["PARTICIPATED_IN"].rename(columns={"source_id": "supplier_node_id", "target_id": "lot_node_id"})
        self.publications = edges["PUBLISHED"][["source_id", "target_id"]].rename(
            columns={"source_id": "customer_node_id", "target_id": "lot_node_id"})

    def category_items(self, category=None):
        category = category or self.graph.manifest["selected_prefix"]
        available = self.graph.nodes["OKPD2Category"].okpd2_code
        if category not in set(available):
            raise ValueError(f"Category is not in the committed graph: {category}")
        codes = self.items.okpd2_code
        return self.items.loc[codes.eq(category) | codes.str.startswith(category + ".", na=False)]

    def relevant_history(self, category=None, supplier_id=None, customer_id=None):
        items = self.category_items(category)
        history = self.history.loc[self.history.lot_node_id.isin(items.lot_node_id)]
        if supplier_id:
            history = history.loc[history.supplier_node_id.eq(supplier_id)]
        if customer_id:
            customer_lots = self.publications.loc[self.publications.customer_node_id.eq(customer_id), "lot_node_id"]
            history = history.loc[history.lot_node_id.isin(customer_lots)]
        return history, items

    @staticmethod
    def _item_summaries(items):
        summaries = {}
        for row in items.itertuples(index=False):
            products, codes = summaries.setdefault(row.lot_node_id, (set(), set()))
            if row.product_name_raw is not None and row.product_name_raw != "":
                products.add(row.product_name_raw)
            codes.add(row.okpd2_code)
        return summaries

    def _record(self, supplier_id, history, item_summaries):
        lot_nodes = sorted_values(history.lot_node_id)
        lots = self.lots.loc[lot_nodes]
        products, codes = set(), set()
        for lot_node in lot_nodes:
            lot_products, lot_codes = item_summaries[lot_node]
            products.update(lot_products)
            codes.update(lot_codes)
        supplier = self.suppliers.loc[supplier_id]
        return {"supplier_id": supplier_id, "supplier_inn": supplier["inn"], "supplier_entity_type": supplier["entity_type"],
            "distinct_lot_count": len(lot_nodes),
            "winning_lot_count": history.loc[history.is_winner.eq("true"), "lot_node_id"].nunique(),
            "nonwinning_record_count": int(history.is_winner.eq("false").sum()),
            "lot_ids": sorted_values(lots.lot_id), "publication_dates": sorted_values(lots.publish_date),
            "example_products": sorted(products)[:3], "okpd2_codes": sorted(codes)}

    def suppliers_by_category(self, category=None, supplier_id=None, customer_id=None, min_lots=1):
        if min_lots < 1:
            raise ValueError("Minimum distinct lots must be at least 1")
        history, items = self.relevant_history(category, supplier_id, customer_id)
        item_summaries = self._item_summaries(items)
        rows = [self._record(key, group, item_summaries) for key, group in history.groupby("supplier_node_id", sort=True)
                if group.lot_node_id.nunique() >= min_lots]
        return pd.DataFrame(rows, columns=Q1_COLUMNS).sort_values(["supplier_inn", "supplier_id"], ignore_index=True)

    def supplier_customer_category(self, category=None, supplier_id=None, customer_id=None, min_lots=2):
        if min_lots < 1:
            raise ValueError("Minimum distinct lots must be at least 1")
        history, items = self.relevant_history(category, supplier_id, customer_id)
        membership = items[["lot_node_id", "okpd2_group"]].drop_duplicates()
        joined = history.merge(self.publications, on="lot_node_id", validate="many_to_one").merge(membership, on="lot_node_id")
        rows = []
        branch_items = {branch: self._item_summaries(frame) for branch, frame in items.groupby("okpd2_group")}
        for (supplier, customer, branch), group in joined.groupby(["supplier_node_id", "customer_node_id", "okpd2_group"], sort=True):
            if group.lot_node_id.nunique() < min_lots:
                continue
            record = self._record(supplier, group, branch_items[branch])
            record.update(customer_id=customer, customer_inn=self.customers.loc[customer, "customer_inn"], okpd2_branch=branch)
            rows.append(record)
        return pd.DataFrame(rows, columns=Q2_COLUMNS).sort_values(["supplier_inn", "customer_inn", "okpd2_branch", "supplier_id"], ignore_index=True)

    def repeated_supplier_evidence(self, category=None, supplier_id=None, customer_id=None, min_lots=2):
        return self.suppliers_by_category(category, supplier_id, customer_id, min_lots)

    def evidence(self, supplier_id, lot_node_id, category=None):
        """Actual nodes and edges; lot context is explicitly not item-level supply."""
        history, items = self.relevant_history(category, supplier_id)
        relation = history.loc[history.lot_node_id.eq(lot_node_id)].sort_values("edge_id")
        if relation.empty:
            raise ValueError("No matching supplier-to-lot evidence")
        matching = items.loc[items.lot_node_id.eq(lot_node_id)].sort_values("item_node_id")
        item_ids = matching.item_node_id.tolist()
        item_nodes = self.graph.nodes["ProcurementItem"].set_index("node_id", drop=False).loc[item_ids]
        return {"supplier": self.suppliers.loc[supplier_id].to_dict(), "lot": self.lots.loc[lot_node_id].to_dict(),
            "participation": relation.rename(columns={"supplier_node_id": "source_id", "lot_node_id": "target_id"}).to_dict("records"),
            "items": item_nodes.to_dict("records"),
            "published": self.graph.edges["PUBLISHED"].loc[self.graph.edges["PUBLISHED"].target_id.eq(lot_node_id)].to_dict("records"),
            "contains": self.graph.edges["CONTAINS"].loc[self.graph.edges["CONTAINS"].target_id.isin(item_ids)].to_dict("records"),
            "classified_as": self.graph.edges["CLASSIFIED_AS"].loc[self.graph.edges["CLASSIFIED_AS"].source_id.isin(item_ids)].to_dict("records"),
            "interpretation": "Supplier participation is lot-level evidence. Items describe the lot; delivery of each item is not established."}


def csv_bytes(frame):
    return display_frame(frame).to_csv(index=False, lineterminator="\n").encode("utf-8")


def save_results(graph, output_dir=TASK / "results"):
    engine = QueryEngine(graph)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    answers = {"q1": engine.suppliers_by_category(), "q2": engine.supplier_customer_category(), "q3": engine.repeated_supplier_evidence()}
    summary = {"engine": "verified committed graph CSV traversal", "cypher_execution": "not executed",
        "manual_source_verification": "not performed", "graph_sha256": graph.manifest["graph_sha256"],
        "graph_manifest_sha256": graph.validation["manifest_sha256"], "category": graph.manifest["selected_prefix"],
        "minimum_distinct_lots": {"q1": 1, "q2": 2, "q3": 2}, "ordering": "supplier INN, then stable identity; Q2 also customer INN and branch",
        "queries": {}}
    for name, frame in answers.items():
        payload = csv_bytes(frame)
        (output_dir / f"{name}_results.csv").write_bytes(payload)
        summary["queries"][name] = {"result_rows": len(frame), "sha256": sha256(payload),
            "distinct_suppliers": int(frame.supplier_id.nunique()),
            "note": "Counts are evidence volume, not supplier rankings or delivery verification."}
    (output_dir / "query_summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    (output_dir / "validation_report.json").write_text(json.dumps(graph.validation, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # A worksheet, never a statement that source-level human checks have occurred.
    lines = ["# Manual source verification worksheet", "", "Status: NOT PERFORMED. Fill in reviewer, date and outcome after checking preserved source data.",
        "", "Raw organizer files are not distributed by this app. Fingerprints and row numbers are locators, not verified raw-record links.", ""]
    for record in answers["q3"].head(3).to_dict("records"):
        history, _ = engine.relevant_history(supplier_id=record["supplier_id"])
        lot_node = sorted(history.lot_node_id.unique())[0]
        evidence = engine.evidence(record["supplier_id"], lot_node)
        lot, relation, item = evidence["lot"], evidence["participation"][0], evidence["items"][0]
        lines += [f"## Supplier {record['supplier_inn']} → lot {lot['lot_id']}", "",
            f"- Supplier node: `{record['supplier_id']}`; lot node: `{lot_node}`; item: `{item['item_id']}`.",
            f"- Lot publication: {lot['publish_date']}; winner observation: {relation['is_winner']}.",
            f"- History source SHA-256: `{relation['source_sha256']}`.", f"- History rows: `{canonical_json(relation['source_row_nos'])}`.",
            f"- History references: `{canonical_json(relation['source_refs'])}`.",
            f"- Item source SHA-256: `{item['source_sha256']}`; row: `{item['source_row_no']}`.",
            f"- Item reference: `{canonical_json(item['source_ref'])}`.",
            "- [ ] Reviewer / date: ______", "- [ ] Source identity, lot, classification and status match: ______",
            "- [ ] Outcome / discrepancies: ______", ""]
    (output_dir / "manual_verification_template.md").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=TASK / "results")
    args = parser.parse_args()
    print(json.dumps(save_results(load_graph(), args.output_dir), indent=2, sort_keys=True))
