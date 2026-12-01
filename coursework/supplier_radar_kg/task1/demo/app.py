"""Supplier Radar — an offline, evidence-led Task 1 catalogue."""
from __future__ import annotations

import html
import json
from pathlib import Path
import sys

import pandas as pd
import streamlit as st

# Streamlit and AppTest may launch this file from outside the repository.
DEMO = Path(__file__).resolve().parent
if str(DEMO) not in sys.path:
    sys.path.insert(0, str(DEMO))
from data_loader import TASK, GRAPH, IntegrityError, display_frame, load_graph, snapshot_key
from query_engine import QueryEngine, csv_bytes
from visualizations import evidence_dot, schema_dot
from presentation_content import (CHAPTERS, DEFENSE, GATES_01, LIMITATION, NODE_NOTES,
                                  QUESTIONS, REBUILD, RELATION_NOTES, catalogue, github_link)

st.set_page_config(page_title="Supplier Radar · Task 1", page_icon="◈", layout="wide")
st.markdown('''<style>
:root {--ink:#182b49;--teal:#167d8d;--paper:#f8f7f2;}
.stApp {background:var(--paper);color:var(--ink);}
[data-testid="stMainBlockContainer"] {max-width:1260px;padding-top:5rem;padding-bottom:4rem;}
[data-testid="stHeader"] {background:#f8f7f2;}
[data-testid="stHeader"] button, [data-testid="stHeader"] [data-testid="stIconMaterial"] {color:#182b49!important;}
[data-testid="stAlertContainer"] {background:#e8f0ef!important;border:1px solid #cbdedb;}
[data-testid="stAlertContainer"] * {color:#182b49;}
[data-testid="stMain"] blockquote {background:#fff;border-left:3px solid #167d8d;padding:1rem;color:#182b49;}
[data-testid="stMain"] [data-testid="stMarkdownContainer"],
[data-testid="stMain"] [data-testid="stMetricLabel"],
[data-testid="stMain"] [data-testid="stWidgetLabel"],
[data-testid="stMain"] [data-testid="stExpander"] summary {color:#182b49!important;}
[data-testid="stMain"] [data-testid="stCaptionContainer"] {color:#526778!important;}
[data-testid="stSidebar"] {background:#182b49;}
[data-testid="stSidebar"] * {color:#f8f7f2;}
[data-testid="stSidebar"] [data-testid="stCaptionContainer"] {opacity:.7;}
h1,h2,h3 {color:#182b49;letter-spacing:-.035em;}
h1 {font-family:Georgia,serif!important;font-size:3.5rem!important;line-height:1.08!important;font-weight:400!important;}
h2 {font-size:1.8rem!important;margin-top:.5rem!important;}
p,li {line-height:1.65;}
a {color:#167d8d;}
.kicker {font-size:.73rem;letter-spacing:.18em;text-transform:uppercase;color:#167d8d;font-weight:700;margin-bottom:1.1rem;}
.lede {font-size:1.17rem;line-height:1.7;max-width:760px;color:#4b6072;}
.story {display:grid;grid-template-columns:1fr 35px 1fr 35px 1fr;gap:12px;align-items:center;margin:2rem 0;}
.story div {padding:1.3rem;border-top:2px solid #167d8d;background:#fff;border-radius:0 0 8px 8px;min-height:130px;}
.story span {font-size:1.5rem;color:#167d8d;text-align:center;}
.story small {color:#6b7d8c;display:block;margin-top:.6rem;}
[data-testid="stMetric"] {padding:1rem 0;border-top:1px solid #cdd7da;}
[data-testid="stMetricValue"] {font-family:Georgia,serif;color:#182b49;}
[data-testid="stExpander"] {background:#ffffff80;border-color:#dce2e3;}
.stButton button,.stDownloadButton button {border-radius:6px;}
.footnote {border-top:1px solid #dce2e3;padding-top:1rem;margin-top:2rem;color:#607486;font-size:.8rem;}
@media(max-width:800px){h1{font-size:2.4rem!important;}.story{grid-template-columns:1fr;}.story span{display:none;}}
@media(prefers-reduced-motion:no-preference){.stButton button{transition:background .15s ease;}}
</style>''', unsafe_allow_html=True)


@st.cache_resource(show_spinner="Verifying the committed graph and preparing paths…")
def verified_engine(snapshot):
    # The snapshot is a cache key; loading still validates all retained bytes.
    return QueryEngine(load_graph())


try:
    engine = verified_engine(snapshot_key())
except (IntegrityError, OSError, ValueError, KeyError) as exc:
    st.error(f"The graph could not be verified. No query results were loaded. {exc}")
    st.stop()
@st.cache_data(show_spinner=False)
def calculate_answer(snapshot, query_name, category, supplier, customer, minimum):
    active = verified_engine(snapshot)
    method = {"Q1": active.suppliers_by_category, "Q2": active.supplier_customer_category,
              "Q3": active.repeated_supplier_evidence}[query_name]
    return method(category, supplier, customer, minimum)


graph = engine.graph
manifest, stats = graph.manifest, graph.manifest["statistics"]

with st.sidebar:
    st.markdown("### ◈ Supplier Radar")
    st.caption("KNOWLEDGE GRAPH CATALOGUE\n\nMarwan M. Al-Falah · Task 1")
    chapter = st.radio("Explore the catalogue", range(8), format_func=lambda i: f"{i + 1:02d}  {CHAPTERS[i]}", key="chapter")
    st.divider()
    st.caption(f"{manifest['history_window']['start'][:4]}–{manifest['history_window']['end_inclusive'][:4]} · OKPD2 {manifest['selected_prefix']}")
    st.caption(f"{stats['total_nodes']:,} nodes · {stats['total_relationships']:,} relationships")
    st.caption("Verified local CSV · No API keys")


def heading(index, subtitle):
    st.markdown(f'<div class="kicker">Task 1 / Chapter {index + 1:02d}</div>', unsafe_allow_html=True)
    st.title(CHAPTERS[index])
    st.markdown(f'<p class="lede">{html.escape(subtitle)}</p>', unsafe_allow_html=True)


def file_access(relative, label=None):
    path = TASK / relative
    st.markdown(f"[{label or relative}]({github_link(relative)})")
    if path.is_file():
        st.download_button("Download " + path.name, path.read_bytes(), file_name=path.name, key="file_" + relative)


def show_evidence(supplier_id, category, key, customer_id=None):
    history, _ = engine.relevant_history(category, supplier_id, customer_id)
    lot_nodes = sorted(history.lot_node_id.unique(), key=lambda value: engine.lots.loc[value, "lot_id"])
    if not lot_nodes:
        st.info("There are no matching lot paths for this selection.")
        return
    lot_id = st.selectbox("Supporting procurement lot", lot_nodes,
        format_func=lambda value: f"{engine.lots.loc[value, 'lot_id']} · {engine.lots.loc[value, 'publish_date']}", key=key + "_lot")
    evidence = engine.evidence(supplier_id, lot_id, category)
    st.graphviz_chart(evidence_dot(evidence), width="stretch")
    st.caption(f"Focused view: first {min(3, len(evidence['items']))} of {len(evidence['items'])} matching item rows. All matching rows are available below.")
    lot, supplier = evidence["lot"], evidence["supplier"]
    left, right = st.columns(2)
    with left:
        st.markdown(f"**Supplier INN:** `{supplier['inn']}`  \n**Supplier ID:** `{supplier['node_id']}`")
        st.markdown(f"**Lot ID:** `{lot['lot_id']}`  \n**Publication:** {lot['publish_date']}  \n**Platform:** {lot['platform']}")
    with right:
        for relation in evidence["participation"]:
            st.markdown(f"**Observed winner:** {relation['is_winner']}  \n**History coverage:** `{relation['coverage_semantics']}`")
        st.markdown(f"**Customer resolution:** `{lot['customer_resolution']}`")
    items = pd.DataFrame(evidence["items"])
    st.dataframe(display_frame(items[["item_id", "product_name_raw", "okpd2_code", "source_row_no", "data_quality_flags"]]), hide_index=True, width="stretch")
    st.caption(LIMITATION)
    with st.expander("Inspect exact provenance, flags and relationship properties"):
        st.markdown("Source references are preserved locators. Original organizer records are not available as web links.")
        st.json(evidence)
        st.download_button("Download this evidence path", json.dumps(evidence, ensure_ascii=False, indent=2),
                           file_name="evidence_path.json", mime="application/json", key=key + "_download")
    st.markdown(" · ".join(f"[{label}]({github_link(path)})" for label, path in [
        ("Supplier nodes", "graph/nodes_suppliers.csv"), ("Lot nodes", "graph/nodes_procurement_lots.csv"),
        ("Item nodes", "graph/nodes_procurement_items.csv"), ("Participation edges", "graph/edges_participated_in.csv"),
        ("Graph builder", "build/03_build_graph.py"), ("Query engine", "demo/query_engine.py")]))


if chapter == 0:
    heading(0, "From scattered procurement records to explainable supplier evidence.")
    st.markdown('''<div class="story"><div><b>01 / Scattered records</b><small>Suppliers, customers, lots and product lines in separate tables.</small></div>
    <span>→</span><div><b>02 / Connected entities</b><small>Stable identities and four explicit relationships.</small></div>
    <span>→</span><div><b>03 / Explainable evidence</b><small>Three questions, real answers and a path back to the source.</small></div></div>''', unsafe_allow_html=True)
    columns = st.columns(4)
    for col, label, value in zip(columns, ["Supplier identities", "Procurement lots", "Connected nodes", "Relationships"],
                               [stats["node_counts"]["Supplier"], stats["node_counts"]["ProcurementLot"], stats["total_nodes"], stats["total_relationships"]]):
        col.metric(label, f"{value:,}")
    left, right = st.columns([1, 1.1], gap="large")
    with left:
        st.subheader("A question needs a path")
        st.write("Which supplier has repeated history in a category? A product row alone cannot answer this. We need to connect its category, its procurement lot, and the supplier history for that lot.")
        st.write("The graph keeps those links explicit. Every answer can be opened and explained using the original identifiers and source references.")
    with right:
        st.graphviz_chart(schema_dot(), width="stretch")
    st.info("Start with Chapter 2 to explore, or open Defense Mode for a six-minute presentation route.")
    st.caption(LIMITATION)

elif chapter == 1:
    heading(1, "A bounded, frozen collection of real structured procurement history.")
    a, b, c = st.columns(3)
    a.metric("History period", f"{manifest['history_window']['start'][:4]}–{manifest['history_window']['end_inclusive'][:4]}")
    b.metric("Selected OKPD2 group", manifest["selected_prefix"])
    c.metric("Item rows", f"{stats['node_counts']['ProcurementItem']:,}")
    st.write("The original canonical tables are procurement_lot, procurement_item, supplier_history and supplier. Gate 1 exported the selected subset; Gate 2 created these graph files. This app reads only the committed graph CSV files.")
    platforms = graph.nodes["ProcurementLot"].groupby("platform", sort=True).size().rename("Lots").reset_index()
    st.dataframe(platforms, hide_index=True, width="stretch")
    st.caption(f"{stats['unresolved_customer_lots']:,} lots have unresolved customers. {stats['flagged_supplier_nodes']:,} supplier identities retain quality flags. Names and product text remain in the source language.")
    st.subheader("Browse the record catalogue")
    kind = st.selectbox("Record type", list(graph.nodes), key="data_kind")
    frame = graph.nodes[kind]
    search = st.text_input("Find an identifier or description", key="data_search")
    filtered = frame
    if search:
        columns = [col for col in ["node_id", "inn", "customer_inn", "lot_id", "product_name_raw", "okpd2_code"] if col in frame]
        mask = pd.Series(False, index=frame.index)
        for col in columns:
            mask |= frame[col].fillna("").str.contains(search, case=False, regex=False)
        filtered = frame.loc[mask]
    st.caption(f"{len(filtered):,} matching records. Showing up to 100 rows in stable file order; use search to narrow the collection.")
    st.dataframe(display_frame(filtered.head(100)), hide_index=True, width="stretch")
    if not filtered.empty:
        selection = st.selectbox("Inspect one record from the displayed rows", filtered.head(100).node_id, key="record")
        st.json(filtered.set_index("node_id", drop=False).loc[selection].to_dict())
    with st.expander("Source delivery fingerprints and frozen input provenance"):
        st.json({"input_commit": manifest["input_commit"], "normalization_version": manifest["normalization_version"],
                 "ingestion_deliveries": manifest["ingestion_deliveries"]})

elif chapter == 2:
    heading(2, "Five node types. Four relationships. Each link has a precise meaning.")
    st.graphviz_chart(schema_dot(), width="stretch")
    st.dataframe(pd.DataFrame([{"Relationship": key, "Meaning": value, "Count": stats["relationship_counts"][key]} for key, value in RELATION_NOTES.items()]), hide_index=True, width="stretch")
    kind = st.selectbox("Inspect a node type", list(NODE_NOTES), key="schema_kind")
    st.write(NODE_NOTES[kind])
    st.metric("Actual nodes of this type", f"{stats['node_counts'][kind]:,}")
    st.dataframe(pd.DataFrame({"Actual property": list(graph.nodes[kind].columns)}), hide_index=True)
    st.json(graph.nodes[kind].iloc[0].to_dict())
    st.subheader("Why an item needs its own node")
    st.write("A lot may contain several product rows and several classification codes. A single product property on a lot would lose this structure. Item nodes retain duplicate lines, exact source rows, and each classification link.")
    st.write("Canonical supplier, lot and item IDs are preserved. Customer IDs are deterministic UUID5 values based on exact recorded INNs. Category keys are okpd2:<code>. History edge IDs preserve canonical history IDs; other edge IDs are deterministic SHA-256 keys.")
    st.caption("Provenance stays on the relevant nodes and edges. No direct supplier-to-item relationship is inferred.")

elif chapter == 3:
    heading(3, "Actual answers, calculated from the verified graph. Open any answer to follow its evidence.")
    query_name = st.radio("Question", list(QUESTIONS), horizontal=True, key="question")
    content = QUESTIONS[query_name]
    st.subheader(content["question"])
    if "original" in content:
        st.caption("Original README wording: " + content["original"])
    st.write(content["why"])
    st.markdown("**Graph path**")
    st.code(content["path"], language=None, wrap_lines=True)
    st.write(content["logic"])
    filters = st.columns([1.2, 1, 1, .8])
    category = filters[0].selectbox("OKPD2 category / branch", sorted(graph.nodes["OKPD2Category"].okpd2_code), key="query_category")
    supplier = filters[1].selectbox("Supplier INN", [None] + engine.suppliers.index.tolist(),
        format_func=lambda value: "All suppliers" if value is None else engine.suppliers.loc[value, "inn"], key="query_supplier")
    customer = filters[2].selectbox("Customer INN", [None] + engine.customers.index.tolist(),
        format_func=lambda value: "All recorded / unresolved" if value is None else engine.customers.loc[value, "customer_inn"], key="query_customer")
    minimum = filters[3].number_input("Min. distinct lots", min_value=1, value=1 if query_name == "Q1" else 2, step=1, key="min_" + query_name)
    with st.spinner("Following the graph relationships…"):
        result = calculate_answer(snapshot_key(), query_name, category, supplier, customer, minimum)
    st.success(f"{len(result):,} {'supplier–customer–branch combinations' if query_name == 'Q2' else 'suppliers'} match this selection.")
    if query_name != "Q1" and minimum == 1:
        st.caption("Exploratory threshold: one lot. These results do not meet the default definition of repeated history (two lots).")
    st.caption("Verified CSV execution · Cypher equivalent supplied, not executed here · Alphabetical INN order, not a ranking")
    if not result.empty:
        page = st.number_input("Result page (50 rows)", min_value=1, max_value=max(1, (len(result) + 49) // 50), value=1, key="page_" + query_name)
        preferred = ["supplier_inn", "customer_inn", "okpd2_branch", "distinct_lot_count", "winning_lot_count",
                     "nonwinning_record_count", "example_products", "okpd2_codes", "lot_ids", "publication_dates",
                     "supplier_entity_type", "supplier_id", "customer_id"]
        visible = [column for column in preferred if column in result]
        st.dataframe(display_frame(result.iloc[(page-1)*50:page*50][visible]), hide_index=True, width="stretch",
            column_config={"supplier_inn": "Supplier INN", "customer_inn": "Customer INN", "okpd2_branch": "OKPD2 branch",
                "distinct_lot_count": "Distinct lots", "winning_lot_count": "Winning lots", "nonwinning_record_count": "Non-winning records",
                "example_products": "Example products", "okpd2_codes": "OKPD2 codes", "lot_ids": "Supporting lot IDs",
                "publication_dates": "Publication dates", "supplier_entity_type": "Entity type"})
        st.download_button("Download all filtered results", csv_bytes(result), file_name=query_name.lower() + "_filtered_results.csv", mime="text/csv")
        st.subheader("Open a supporting example")
        index = st.selectbox("Result to inspect", range(len(result)), format_func=lambda i:
            str(result.iloc[i]["supplier_inn"]) + (" / customer " + result.iloc[i]["customer_inn"] if query_name == "Q2" else "") + f" · {result.iloc[i]['distinct_lot_count']} lots", key="answer_" + query_name)
        record = result.iloc[index]
        show_evidence(record.supplier_id, category, "answer_path_" + query_name,
                      record.customer_id if query_name == "Q2" else customer)
    else:
        st.info("No matching evidence. Reduce the threshold or select a broader category.")
    with st.expander("Runnable Cypher and query explanation"):
        file_access("queries/" + content["file"], "Open the equivalent Cypher query on GitHub")
        st.code((TASK / "queries" / content["file"]).read_text(), language="cypher")
        st.write("The default saved CSV results use the full selected group and minimums 1 / 2 / 2. Interactive filters calculate new results locally. See queries/README.md for parameter and import conventions.")
    st.warning(LIMITATION + " Q2 excludes lots without a recorded customer. Coverage differs by platform; flagged identifiers are retained.")

elif chapter == 4:
    heading(4, "One answer is only useful if we can trace the records behind it.")
    category = st.selectbox("Evidence category / branch", sorted(graph.nodes["OKPD2Category"].okpd2_code), key="evidence_category")
    history, _ = engine.relevant_history(category)
    ids = sorted(history.supplier_node_id.unique(), key=lambda value: engine.suppliers.loc[value, "inn"])
    if ids:
        supplier = st.selectbox("Choose supplier INN", ids, format_func=lambda value: engine.suppliers.loc[value, "inn"], key="evidence_supplier")
        show_evidence(supplier, category, "explorer")
    else:
        st.info("No supplier history for this category.")

elif chapter == 5:
    heading(5, "Checks establish structural reliability. Clear limits keep the interpretation honest.")
    st.subheader("Verified in this session")
    st.json(graph.validation)
    st.caption("This report is recalculated when local graph files change. Gate 2's committed validation report is shown separately below.")
    st.subheader("What the graph deliberately preserves")
    st.write(f"{stats['unresolved_customer_lots']:,} lots have no recorded customer identity. They remain as lots, but have no PUBLISHED edge. No fake customer is created. Their supplier and item evidence remains available for Q1 and Q3.")
    st.write("No supplier-to-item edge exists. History links suppliers to lots, so it cannot prove delivery of any individual line. Retained quality flags, date mismatches and invalid identifiers remain inspectable.")
    coverage = graph.edges["PARTICIPATED_IN"].groupby(["platform", "coverage_semantics", "is_winner"], sort=True).size().rename("Observed relations").reset_index()
    st.dataframe(coverage, hide_index=True, width="stretch")
    st.write("AIS_GZ contains observed winner rows only. EM contains observed winner and non-winner rows. These are different coverage rules; neither establishes complete participant coverage or fulfilled delivery.")
    with st.expander("Gate 2 validation, known limitations and reproducibility"):
        st.json(manifest["validation"])
        for limitation in manifest["known_data_quality_limitations"]:
            st.write("• " + limitation)
        st.write("Gate 2 tests rebuild the graph into temporary directories and compare deterministic bytes. The demo does not rebuild any gate.")
    st.subheader("Manual source verification: not performed")
    st.write("A human can use this worksheet to compare sample paths with preserved organizer source files. Hash checks do not substitute for that review.")
    file_access("results/manual_verification_template.md")
    file_access("results/validation_report.json")
    file_access("graph/graph_manifest.json")

elif chapter == 6:
    heading(6, "Every artifact has a location. Every result has a reproducible local path.")
    st.dataframe(pd.DataFrame(catalogue(TASK)), column_config={"GitHub": st.column_config.LinkColumn("GitHub", display_text="Open file ↗")}, hide_index=True, width="stretch", height=500)
    st.subheader("Reproduce from the frozen files")
    st.code(REBUILD, language="bash")
    st.caption("The catalogue itself does not run these rebuild commands. Use a fresh temporary graph output path so the frozen graph remains unchanged.")
    with st.expander("Historical Gates 0 and 1: original database required"):
        st.code(GATES_01, language="bash")
        st.write("These commands are documentation only. The app never accesses PostgreSQL, external APIs or Task 2 inputs. Reproduction of the original canonical snapshot also requires the preserved original data.")
    st.subheader("Saved default query execution")
    st.json(json.loads((TASK / "results/query_summary.json").read_text()))
    for name in ["q1", "q2", "q3"]:
        file_access(f"results/{name}_results.csv")

else:
    heading(7, "A six-minute route through the project, with simple words and evidence ready to open.")
    total_seconds = sum(step["seconds"] for step in DEFENSE)
    st.caption(f"Planned speaking time: {total_seconds // 60} minutes · 8 stops · use the sidebar to open each chapter")
    index = st.selectbox("Presentation stop", range(8), format_func=lambda i: f"{i+1:02d} / {CHAPTERS[i]} · {DEFENSE[i]['seconds']} seconds", key="defense_stop")
    step = DEFENSE[index]
    st.progress((index + 1) / 8)
    st.subheader("Show")
    st.write(step["show"])
    st.subheader("Say")
    st.markdown("> " + step["say"])
    st.subheader("Transition")
    st.write(step["transition"])
    st.subheader("Be ready to answer")
    for question, answer in step["qa"]:
        with st.expander(question, expanded=True):
            st.write(answer)
    with st.expander("All professor questions"):
        for stop in DEFENSE:
            for question, answer in stop["qa"]:
                st.markdown(f"**{question}**  \n{answer}")
    script = "# Supplier Radar — six-minute defense route\n\n" + "\n\n".join(
        f"## {i+1}. {CHAPTERS[i]} ({s['seconds']} seconds)\n\nShow: {s['show']}\n\nSay: {s['say']}\n\nTransition: {s['transition']}\n\n" +
        "\n\n".join(f"Q: {q}\n\nA: {a}" for q,a in s["qa"]) for i,s in enumerate(DEFENSE))
    st.download_button("Download the complete defense script", script, file_name="defense_script.md", mime="text/markdown")

st.markdown(f'<div class="footnote">Supplier Radar / Task 1 · Structured history only · Graph fingerprint {html.escape(manifest["graph_sha256"][:16])}…</div>', unsafe_allow_html=True)
