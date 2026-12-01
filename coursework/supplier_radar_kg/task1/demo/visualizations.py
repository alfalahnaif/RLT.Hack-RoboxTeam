"""Small Graphviz diagrams; never attempt to render the complete graph."""
import json

COLORS = {"Supplier": "#167d8d", "Customer": "#4c668c", "ProcurementLot": "#182b49",
          "ProcurementItem": "#716287", "OKPD2Category": "#8b6b39"}


def quoted(text):
    return json.dumps(str(text), ensure_ascii=False)


def diagram(nodes, edges):
    lines = ['digraph G {', 'graph [rankdir=LR, bgcolor="transparent", pad="0.25", nodesep="0.5", ranksep="0.8"];',
             'node [shape=box, style="rounded,filled", fontname="Arial", fontsize=12, margin="0.18,0.14", fontcolor="white", penwidth=0];',
             'edge [fontname="Arial", fontsize=10, color="#779099", fontcolor="#42566b", arrowsize=0.7];']
    for key, kind, label in nodes:
        lines.append(f'{quoted(key)} [label={quoted(label)}, fillcolor={quoted(COLORS[kind])}];')
    for source, target, label in edges:
        lines.append(f'{quoted(source)} -> {quoted(target)} [label={quoted(label)}];')
    return "\n".join(lines + ['}'])


def schema_dot():
    return diagram([(kind, kind, kind) for kind in COLORS], [
        ("Supplier", "ProcurementLot", "PARTICIPATED_IN"), ("Customer", "ProcurementLot", "PUBLISHED"),
        ("ProcurementLot", "ProcurementItem", "CONTAINS"), ("ProcurementItem", "OKPD2Category", "CLASSIFIED_AS")])


def evidence_dot(evidence, max_items=3):
    supplier, lot = evidence["supplier"], evidence["lot"]
    nodes = [("s", "Supplier", "Supplier\n" + supplier["inn"]),
             ("l", "ProcurementLot", "Lot\n" + lot["lot_id"] + "\n" + lot["publish_date"])]
    status = ", ".join(sorted({r["is_winner"] for r in evidence["participation"]}))
    edges = [("s", "l", "PARTICIPATED_IN\nwinner=" + status)]
    if evidence["published"]:
        nodes.append(("c", "Customer", "Customer\n" + lot["customer_inn"]))
        edges.append(("c", "l", "PUBLISHED"))
    seen_categories = set()
    for index, item in enumerate(evidence["items"][:max_items]):
        key, cat = f"i{index}", "category:" + item["okpd2_code"]
        name = item["product_name_raw"] or "Missing product description"
        nodes.append((key, "ProcurementItem", name[:65] + ("…" if len(name) > 65 else "")))
        if cat not in seen_categories:
            nodes.append((cat, "OKPD2Category", item["okpd2_code"]))
            seen_categories.add(cat)
        edges.extend([("l", key, "CONTAINS"), (key, cat, "CLASSIFIED_AS")])
    return diagram(nodes, edges)
