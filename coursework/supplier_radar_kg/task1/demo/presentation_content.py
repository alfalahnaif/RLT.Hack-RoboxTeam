"""Simple English narrative, file catalogue and a six-minute defense route."""
from urllib.parse import quote

BRANCH_URL = "https://github.com/alfalahnaif/RLT.Hack-RoboxTeam/tree/course/kg-task1-marwan"
FILE_URL = BRANCH_URL.replace("/tree/", "/blob/")
TASK_PATH = "coursework/supplier_radar_kg/task1/"
CHAPTERS = ["Welcome to Supplier Radar", "Explore the Data", "Understand the Knowledge Graph",
            "Three Questions, Three Answers", "Follow the Evidence", "Data Quality and Reliability",
            "Code Catalogue and Reproducibility", "Defense Mode"]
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


# 45 + 40 + 50 + 80 + 55 + 40 + 30 + 20 = 360 seconds.
DEFENSE = [
    {"chapter": 1, "seconds": 45, "show": "Opening story and the verified graph totals.",
     "say": "My project is Supplier Radar. I use structured procurement history to connect suppliers, customers and product categories. Separate tables contain facts, but the links are hard to follow. The graph makes these links clear and lets us explain each answer with evidence.",
     "transition": "First, let me show the data behind the graph.",
     "qa": [("Why did you choose a Knowledge Graph?", "My questions follow several links. A graph makes those paths explicit and easy to inspect.")]},
    {"chapter": 2, "seconds": 40, "show": "Scope, platforms and one real procurement record.",
     "say": "I use the frozen structured export for 2024 and 2025. The owner selected OKPD2 group 26.20 after profiling real data. It has enough suppliers and repeated lot history for these questions. The app reads committed CSV files, so it works without the production database.",
     "transition": "Now I will explain how the records become a graph.",
     "qa": [("Why did you select OKPD2 26.20?", "The real-data profile showed enough distinct suppliers and repeated evidence. The owner approved this branch; it was not selected automatically.")]},
    {"chapter": 3, "seconds": 50, "show": "Five node types, four relationships, and one item node's properties.",
     "say": "There are five node types and four relationship types. A customer publishes a lot. A supplier participates in a lot. The lot contains item rows, and each item has a classification code. Item nodes keep product descriptions, classifications and source rows separate.",
     "transition": "These paths let me answer the three project questions.",
     "qa": [("Why is ProcurementItem a separate node?", "One lot can contain several products and codes. Separate item nodes preserve each row and its source."),
            ("How are supplier identities represented?", "I preserve the canonical supplier ID and INN. KPP is a property. Invalid identifiers remain flagged.")]},
    {"chapter": 4, "seconds": 80, "show": "Q1 results, Q2 repeated supplier–customer pairs, and Q3 repeat suppliers. Open one supporting result.",
     "say": "Question one finds suppliers linked to lots with a matching item category. Question two follows suppliers and customers through the same lots. Question three requires repeated history. By default, repeated means at least two distinct lots. Multiple items in one lot do not count as repeat history. These answers are calculated from verified CSV relationships. Cypher equivalents are supplied separately and have not been executed here.",
     "transition": "Let us inspect the evidence behind one answer.",
     "qa": [("Does served mean the supplier delivered the order?", "No. It is the original question wording. The data proves a lot-level history link, not completed delivery.")]},
    {"chapter": 5, "seconds": 55, "show": "A supplier → lot → item → category path, winner status and source references.",
     "say": "This is a real supplier history edge. We can inspect the lot date, product text, category, platform and winner status. The source hash and row numbers tell us where the record came from. They do not mean that a human has checked the original row. That check is still marked as not performed.",
     "transition": "Next, I will explain the checks and the limits.",
     "qa": [("Why is there no direct supplier-to-item edge?", "Supplier history belongs to the lot. A direct edge would claim more than the data supports.")]},
    {"chapter": 6, "seconds": 40, "show": "Live integrity report, unresolved customers and platform coverage.",
     "say": "The loader checks the manifest hash, file hashes, counts, unique IDs and relationship endpoints. Missing customer INNs remain unresolved, so these lots have no PUBLISHED edge. I do not create fake customers. AIS_GZ shows observed winners only. EM shows observed winners and non-winners. Neither source proves complete participation or delivery.",
     "transition": "All code and outputs are available for reproduction.",
     "qa": [("How do you know that relationships are valid?", "Automated checks verify IDs, types and endpoint existence. Gate 2 tests also rebuild the same graph in temporary folders."),
            ("What are the limitations of the data?", "Coverage is incomplete. Some identities are missing or flagged. A history link is not proof of delivery.")]},
    {"chapter": 7, "seconds": 30, "show": "Code catalogue, saved results and the reproducibility commands.",
     "say": "Another person can install the demo requirements, verify the committed files and run the queries locally. The results use stable sorting and have saved checksums. Rebuilding Gate 2 needs only the frozen export. Recreating Gates 0 and 1 also needs the original canonical database.",
     "transition": "I will finish by stating the boundary of this task.",
     "qa": [("How can another person rebuild the graph?", "Run the documented Gate 2 command on the frozen export. It verifies the input before writing to a separate output directory.")]},
    {"chapter": 8, "seconds": 20, "show": "Final boundary statement and invite questions.",
     "say": "Task 1 uses structured procurement records. It provides an explainable graph and three runnable questions. Task 2 is a separate later stage for enrichment. No Task 2 data, website search or language model output is used here. Thank you. I am ready for your questions.",
     "transition": "Questions and evidence review.",
     "qa": [("What is the difference between Task 1 and Task 2?", "Task 1 builds and queries structured history. Task 2 is later enrichment work, and is outside this application.")]},
]
