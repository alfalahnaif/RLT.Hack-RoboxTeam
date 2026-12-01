"""Simple English project narrative, schema notes and file catalogue."""
from urllib.parse import quote

BRANCH_URL = "https://github.com/alfalahnaif/RLT.Hack-RoboxTeam/tree/course/kg-task1-marwan"
FILE_URL = BRANCH_URL.replace("/tree/", "/blob/")
TASK_PATH = "coursework/supplier_radar_kg/task1/"
CHAPTERS = ["Welcome to Supplier Radar", "Explore the Data", "Understand the Knowledge Graph",
            "Three Questions, Three Answers", "Follow the Evidence", "Data Quality and Reliability",
            "Code Catalogue and Reproducibility"]
QUESTIONS = {
    "Q1": {"title": "Supplier participation", "question": "Which suppliers participated in or won procurements containing products from the selected OKPD2 category?",
        "why": "Find suppliers with observable history in the chosen category.",
        "path": "Supplier → PARTICIPATED_IN → ProcurementLot → CONTAINS → ProcurementItem → CLASSIFIED_AS → OKPD2Category",
        "logic": "Find matching classified items. Follow their lots back to suppliers. Count each lot once per supplier, then separate winning lots from non-winning history records.",
        "file": "q1_suppliers_by_category.cypher"},
    "Q2": {"title": "Supplier and customer relationships", "question": "Which suppliers repeatedly served customers purchasing products from the same OKPD2 branch?",
        "original": "Which customers purchased products from the same OKPD2 branch, and which suppliers served these customers?",
        "why": "Find repeated supplier–customer evidence within a product branch.",
        "path": "Supplier → PARTICIPATED_IN → ProcurementLot ← PUBLISHED ← Customer; ProcurementLot → CONTAINS → ProcurementItem → CLASSIFIED_AS → OKPD2Category",
        "logic": "Match suppliers and recorded customers through the same lots and classified items. Group by supplier, customer and actual OKPD2 group. Require the chosen number of distinct lots.",
        "file": "q2_supplier_customer_category.cypher"},
    "Q3": {"title": "Repeated historical evidence", "question": "Which suppliers have repeated historical evidence of supplying products in the selected procurement category?",
        "why": "Separate repeat lot history from a single isolated observation.",
        "path": "Supplier → PARTICIPATED_IN → ProcurementLot → CONTAINS → ProcurementItem → CLASSIFIED_AS → OKPD2Category",
        "logic": "Use the same category path as Q1. Keep suppliers linked to at least two distinct lots by default. Repeated item rows in one lot never create repeated history.",
        "file": "q3_repeated_supplier_evidence.cypher"},
}
LIMITATION = "Participation and winner observations describe procurement lots. They do not prove completed delivery or that a supplier supplied every item in a lot."
NODE_NOTES = {
    "Supplier": "A recorded supplier identity. The canonical supplier ID and INN are preserved. KPP does not define identity. Flagged identifiers remain visible; a checksum is not legal registry verification.",
    "Customer": "A recorded customer INN with a stable UUID5 identity. Customer names are unavailable. Missing INNs create no placeholder customer.",
    "ProcurementLot": "A procurement event. The canonical UUID is the node ID; the original lot ID, date, platform and source location remain properties.",
    "ProcurementItem": "One item row inside a lot. A lot may have many descriptions and codes. A separate node keeps each classification and source row, including identical item lines.",
    "OKPD2Category": "A recorded canonical classification code and its group. No external category names or taxonomy hierarchy are invented.",
}
RELATION_NOTES = {
    "PUBLISHED": "A recorded customer published this lot.", "PARTICIPATED_IN": "A supplier has a canonical history record for this lot; is_winner preserves the observed status.",
    "CONTAINS": "A lot contains this item row.", "CLASSIFIED_AS": "This item has this recorded OKPD2 code.",
}
REBUILD = '''# From the repository root. Use Python 3.11 or newer.
python -m venv .venv
# Activate your virtual environment, then:
python -m pip install -r coursework/supplier_radar_kg/task1/demo/requirements.txt
python -m pip install -r coursework/supplier_radar_kg/requirements-kg.txt
# Optional Gate 2 reproduction: reads frozen Gate 1 files; no PostgreSQL.
python coursework/supplier_radar_kg/task1/build/03_build_graph.py --output-dir /tmp/supplier-radar-graph-check
python coursework/supplier_radar_kg/task1/demo/query_engine.py
python -m pytest -q coursework/supplier_radar_kg/task1/tests
streamlit run coursework/supplier_radar_kg/task1/demo/app.py'''
GATES_01 = '''# Historical reproduction only: requires the original populated canonical DB.
# Set DATABASE_URL securely; no database is needed by the demo or query engine.
python coursework/supplier_radar_kg/task1/build/01_profile_subset.py --output-dir /tmp/supplier-radar-profile-check
python coursework/supplier_radar_kg/task1/build/02_export_structured.py --output-dir /tmp/supplier-radar-subset-check'''


def github_link(relative, directory=False):
    return (BRANCH_URL if directory else FILE_URL) + "/" + quote(TASK_PATH + relative, safe="/")


def catalogue(task):
    entries = [
        ("Gate 0 profiler", "build/01_profile_subset.py"), ("Gate 1 exporter", "build/02_export_structured.py"),
        ("Gate 2 graph builder", "build/03_build_graph.py"), ("Subset selection", "config/subset.yaml"),
        ("Frozen source manifest", "data/subset/manifest.json"), ("Graph manifest", "graph/graph_manifest.json"),
        ("Graph statistics", "graph/graph_statistics.md"), ("Task 1 documentation", "README.md"),
        ("Demo guide", "demo/README.md"), ("Demo requirements", "demo/requirements.txt"),
        ("Verification report", "demo/VERIFICATION.md"), ("Query guide", "queries/README.md"),
    ]
    for folder, pattern in [("graph", "*.csv"), ("tests", "test_*.py"), ("queries", "*.cypher"), ("results", "*"), ("demo", "*.py")]:
        for path in sorted((task / folder).glob(pattern)):
            if path.is_file():
                relative = path.relative_to(task).as_posix()
                entries.append((path.name, relative))
    return [{"Resource": label, "Path": path, "GitHub": github_link(path)} for label, path in entries]
