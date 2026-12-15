"""Blind annotation workbench. It reads passages and the official taxonomy, not model outputs."""
from __future__ import annotations

import sys
import os
from pathlib import Path

import streamlit as st

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
import workbench

# UI tests can isolate all writes without touching the actual evaluation workspace.
workbench.WORK = Path(os.environ.get("SUPPLIER_RADAR_ANNOTATION_WORKSPACE", str(workbench.WORK))).resolve()
SESSION_PATH = workbench.WORK / "session.json"
ARABIC_NOTE = (
    "هذه شاشة للتعليق البشري. النص الروسي هو الدليل الأصلي. "
    "أي ترجمة مساعدة لا تختار الدور أو العلاقة أو رمز التصنيف، ولا تغيّر مواضع الأدلة."
)


def _passages():
    if "passages" not in st.session_state:
        st.session_state.passages = workbench.load_blind_passages()
        st.session_state.names = workbench.supplier_names()
        st.session_state.catalog = workbench.load_taxonomy()
        st.session_state.session = workbench.load_session(SESSION_PATH, st.session_state.passages)
        st.session_state.index = 0
    return st.session_state.passages


def _save(allow_shrink: bool) -> None:
    workbench.save_session(SESSION_PATH, st.session_state.session, allow_shrink=allow_shrink)
    st.success("Saved. The blank templates were not changed.")


def _current():
    passages = _passages()
    return passages[st.session_state.index]


def _stored(passage_id: str) -> dict:
    return st.session_state.session["passages"][passage_id]


def _render_dashboard(errors: list[str]) -> None:
    counts = workbench.progress(st.session_state.session)
    columns = st.columns(4)
    columns[0].metric("Passages", counts["passages"])
    columns[1].metric("Completed", counts["completed_passages"])
    columns[2].metric("Remaining", counts["remaining_passages"])
    columns[3].metric("Completion", f"{counts['completion_percentage']:.0f}%")
    more = st.columns(4)
    more[0].metric("Positive facts", counts["positive_annotations"])
    more[1].metric("Explicit negatives", counts["explicit_negative_annotations"])
    more[2].metric("Uncertain", counts["uncertain_annotations"])
    more[3].metric("Validation errors", len(errors))
    st.caption(f"Evaluation status: {counts['status']}")


def _navigate(passages: list[dict]) -> None:
    labels = {"unannotated": "Unannotated", "with_facts": "Annotated with facts",
              "no_relevant_facts": "Annotated with no relevant facts", "needs_review": "Requires further review"}
    query = st.sidebar.text_input("Search passage ID", key="search_id")
    status_filter = st.sidebar.selectbox("Filter by status", ["All"] + list(labels), key="status_filter")
    visible = []
    for index, passage in enumerate(passages):
        status = _stored(passage["passage_id"])["work_status"]
        if query and query not in passage["passage_id"]:
            continue
        if status_filter != "All" and status != status_filter:
            continue
        visible.append(index)
    if not visible:
        st.sidebar.warning("No passage matches this filter.")
        return
    if st.session_state.index not in visible:
        st.session_state.index = visible[0]
    pending = st.session_state.pop("next_passage", None)
    if pending is not None and pending in visible:
        st.session_state.index = pending
        st.session_state.passage_picker = pending
    position = visible.index(st.session_state.index)
    previous, nxt = st.sidebar.columns(2)
    if previous.button("Previous", disabled=position == 0):
        st.session_state.next_passage = visible[position - 1]
        st.rerun()
    if nxt.button("Next", disabled=position == len(visible) - 1):
        st.session_state.next_passage = visible[position + 1]
        st.rerun()
    if st.sidebar.button("Next unannotated"):
        for index in visible[position + 1:] + visible[:position]:
            if _stored(passages[index]["passage_id"])["work_status"] == "unannotated":
                st.session_state.next_passage = index
                st.rerun()
    choice = st.sidebar.selectbox(
        "Passage",
        visible,
        index=position,
        format_func=lambda index: passages[index]["passage_id"],
        key="passage_picker",
    )
    st.session_state.index = choice


def _guidelines() -> None:
    with st.expander("Annotation guidelines", expanded=False):
        st.markdown(workbench.GUIDELINES.read_text(encoding="utf-8"))
        st.markdown((APP_DIR / "guidelines_panel.md").read_text(encoding="utf-8"))


def _render_passage() -> None:
    passage = _current()
    stored = _stored(passage["passage_id"])
    name = st.session_state.names.get(passage["inn"]) or "Name not recorded"
    st.caption(f"Passage {st.session_state.index + 1} of {len(st.session_state.passages)}")
    st.subheader(passage["passage_id"])
    st.write(f"**Supplier:** {name}")
    st.write(f"**INN:** {passage['inn']}")
    st.write(f"**Supplier node:** {passage['supplier_node_id']}")
    st.write(f"**Page title:** {passage['page_title']}")
    st.write(f"**Source URL:** {passage['source_url']}")
    st.markdown("**Russian source**")
    st.text(passage["russian_text"])
    with st.expander("Copy original Russian text"):
        st.code(passage["russian_text"], language=None, wrap_lines=True)
    st.text_area(
        "Optional Arabic or English reading aid",
        value=stored.get("translation_note") or "",
        key=f"aid-{passage['passage_id']}",
        help="This note is assistance. It is not evidence and it does not set a label.",
    )
    labels = {
        "unannotated": "Unannotated",
        "with_facts": "Annotated with facts",
        "no_relevant_facts": "Annotated with no relevant facts",
        "needs_review": "Requires further review",
    }
    status = st.radio(
        "Passage status",
        list(labels),
        format_func=lambda item: labels[item],
        index=list(labels).index(stored["work_status"]),
        key=f"status-{passage['passage_id']}",
    )
    notes = st.text_area("Reviewer notes", value=stored.get("reviewer_notes") or "", key=f"notes-{passage['passage_id']}")
    st.markdown("**Saved facts**")
    if stored["facts"]:
        for number, fact in enumerate(stored["facts"], start=1):
            st.write(f"{number}. `{fact.get('span')}` — role `{fact.get('role_label') or '—'}` — relation `{fact.get('relation') or '—'}`")
        removal = st.selectbox("Fact to remove", range(len(stored["facts"])),
                               format_func=lambda index: stored["facts"][index]["span"], key=f"remove-{passage['passage_id']}")
        if st.button("Remove selected fact"):
            del stored["facts"][removal]
            st.rerun()
    else:
        st.caption("No facts saved for this passage.")
    _fact_form(passage, status, notes)


def _fact_form(passage: dict, status: str, notes: str) -> None:
    st.markdown("**Add a fact**")
    span = st.text_input("Exact Russian span", key=f"span-{passage['passage_id']}")
    matches = workbench.locate_span(passage["russian_text"], span) if span else []
    chosen = None
    if span and not matches:
        st.error("That span is not in the Russian text.")
    elif len(matches) == 1:
        chosen = matches[0]
        st.caption(f"Offsets {chosen['start']}–{chosen['end']}")
    elif len(matches) > 1:
        chosen = st.selectbox(
            "This span occurs more than once. Choose the position.",
            matches,
            format_func=lambda item: f"{item['start']}–{item['end']}",
            key=f"occ-{passage['passage_id']}",
        )
    role = st.selectbox("Supplier role", ["", *workbench.ROLES], key=f"role-{passage['passage_id']}")
    relation = st.selectbox(
        "Supplier-product relation",
        ["", "unresolved", *workbench.RELATIONS],
        format_func=lambda item: {"": "No relation selected", "unresolved": "Unresolved relation"}.get(item, item),
        key=f"relation-{passage['passage_id']}",
    )
    concept = st.text_input("Normalized Russian product concept", key=f"concept-{passage['passage_id']}")
    evidence = st.selectbox(
        "Evidence state",
        ["", *workbench.EVIDENCE_STATES],
        format_func=lambda item: item or "No evidence state selected",
        key=f"state-{passage['passage_id']}",
        help="اختر الحكم بنفسك: positive دليل واضح، ambiguous غير محسوم، out_of_scope خارج النطاق. لا توجد إجابة محددة مسبقاً.",
    )
    third_party = st.checkbox("The statement is about another company", key=f"third-{passage['passage_id']}")
    category_decision = st.selectbox(
        "OKPD2 decision",
        list(workbench.CATEGORY_DECISIONS),
        format_func=lambda item: item or "No category decision",
        key=f"catdec-{passage['passage_id']}",
    )
    query = st.text_input("Search official codes or titles", key=f"tax-{passage['passage_id']}")
    choices = workbench.search_taxonomy(st.session_state.catalog, query)
    code = ""
    if category_decision in {"confident", "broad"}:
        picked = st.selectbox(
            "Official taxonomy code",
            ["", *choices],
            format_func=lambda item: "Choose a code" if item == "" else f"{item['code']} — {item['name']}",
            key=f"code-{passage['passage_id']}",
        )
        if picked:
            code = picked["code"]
            parent = f"{picked['parent']} {picked['parent_name']}".strip()
            st.caption(f"Parent: {parent or 'none'}. Historical procurement phrases are not official notes.")
            if picked["historical_phrases"]:
                st.caption("Observed procurement wording: " + "; ".join(picked["historical_phrases"][:3]))
    uncertainty = st.text_input("Uncertainty or unresolved reason", key=f"why-{passage['passage_id']}")
    if third_party:
        uncertainty = (uncertainty + " third_party_attribution").strip()
    if relation == "unresolved":
        uncertainty = (uncertainty + " unresolved_relation").strip()
    stored_relation = "" if relation in {"", "unresolved"} else relation
    code_missing = category_decision in {"confident", "broad"} and not code
    if st.button("Add fact to this passage", disabled=chosen is None or status != "with_facts" or code_missing or not evidence):
        fact = {
            "span": chosen["span"], "start": chosen["start"], "end": chosen["end"],
            "fact_type": "role" if role else "product",
            "role_label": role, "normalized_concept": concept, "relation": stored_relation,
            "supplier_node_id": passage["supplier_node_id"], "okpd2_code": code,
            "evidence_state": evidence, "uncertainty": uncertainty, "category_decision": category_decision,
        }
        _stored(passage["passage_id"])["facts"].append(fact)
        st.rerun()
    save = st.button("Save passage")
    save_next = st.button("Save and Next")
    if save or save_next:
        row = _stored(passage["passage_id"])
        row["work_status"] = status
        row["reviewer_notes"] = notes
        row["translation_note"] = st.session_state.get(f"aid-{passage['passage_id']}", "")
        if status == "unannotated":
            row["annotator"] = ""
            row["annotation_date"] = ""
        else:
            row["annotator"] = st.session_state.annotator.strip()
            row["annotation_date"] = workbench.datetime.now(workbench.timezone.utc).date().isoformat()
        if status == "no_relevant_facts":
            row["facts"] = []
        try:
            errors = workbench.validate_session(st.session_state.session, st.session_state.passages, st.session_state.catalog)
            if errors:
                st.error("Not saved: " + "; ".join(errors[:5]))
            else:
                _save(allow_shrink=True)
                if save_next and st.session_state.index + 1 < len(st.session_state.passages):
                    st.session_state.next_passage = st.session_state.index + 1
                    st.rerun()
        except workbench.AnnotationLoss as error:
            st.error(str(error))


def _exports(errors: list[str]) -> None:
    st.sidebar.markdown("**Export**")
    if st.sidebar.button("Save draft"):
        rows = workbench.export_passages(st.session_state.session, st.session_state.passages)
        workbench.write_jsonl(workbench.WORK / "draft_annotations.jsonl", rows)
        st.sidebar.success("Draft written. Gold was not frozen.")
    ready = workbench.progress(st.session_state.session)["status"] == "READY" and not errors
    confirm = st.sidebar.checkbox("Confirm that every passage has a human decision", disabled=not ready)
    if st.sidebar.button("Export validated gold", disabled=not ready or not confirm):
        try:
            workbench.freeze_gold(st.session_state.session, st.session_state.passages, st.session_state.catalog, workbench.WORK, confirm=True)
        except workbench.GoldExportBlocked as error:
            st.sidebar.error(str(error))
        else:
            st.sidebar.warning("Gold file written in the workspace only. Scientific scores were not calculated.")


def _source_review() -> None:
    rows = workbench.load_source_review()
    evaluation_ids = {row["passage_id"] for row in st.session_state.passages}
    complete = workbench.gold_is_frozen(workbench.WORK, st.session_state.passages, st.session_state.catalog)
    visible, hidden = workbench.visible_source_reviews(rows, evaluation_ids, complete)
    st.subheader("Source review")
    st.write(f"Visible records: {len(visible)}. Hidden until blind annotation is complete: {len(hidden)}.")
    if not visible:
        st.info("No source-review record is available in this mode.")
        return
    labels = [f"{row['kind']} · {row['fact_id']}" for row in visible]
    selected = st.selectbox("Record", range(len(visible)), format_func=lambda index: labels[index])
    row = visible[selected]
    saved = (st.session_state.session.get("source_review") or {}).get(row["fact_id"], {})
    name = st.session_state.names.get(row["inn"]) or ""
    st.write(f"**Supplier:** {name}")
    st.write(f"**INN:** {row['inn']}")
    st.write(f"**Supplier node:** {row['supplier_node_id']}")
    st.write(f"**Fact state:** {row['fact_state']}")
    st.write(f"**Source URL:** {row['source_url']}")
    st.write(f"**Span:** {row['evidence_span']}")
    st.write(f"**Locator:** {row['fact_id']}")
    if row["kind"] == "historical_path":
        st.write(row["notes"])
    decision = st.selectbox("Review decision", list(workbench.REVIEW_DECISIONS),
                            index=list(workbench.REVIEW_DECISIONS).index(saved.get("review_decision", "")))
    notes = st.text_input("Review notes", value=saved.get("notes", ""))
    if st.button("Save source review"):
        st.session_state.session = workbench.apply_source_decision(
            st.session_state.session, row["fact_id"], decision, st.session_state.annotator.strip(),
            workbench.datetime.now(workbench.timezone.utc).date().isoformat(), notes)
        _save(allow_shrink=True)
        exported = workbench.export_source_review(rows, st.session_state.session, evaluation_ids, complete)
        destination = workbench.WORK / "source_review_export.csv"
        destination.parent.mkdir(parents=True, exist_ok=True)
        import csv
        with destination.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(exported[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(exported)


def main() -> None:
    st.set_page_config(page_title="Supplier Radar annotation", layout="wide")
    st.title("Supplier Radar human annotation")
    st.caption(ARABIC_NOTE)
    _passages()
    st.session_state.annotator = st.sidebar.text_input(
        "Annotator",
        value=st.session_state.session.get("annotator") or "",
    )
    st.session_state.session["annotator"] = st.session_state.annotator
    errors = workbench.validate_session(st.session_state.session, st.session_state.passages, st.session_state.catalog)
    mode = st.sidebar.radio("Mode", ["Blind annotation", "Source review"])
    _render_dashboard(errors)
    if mode == "Blind annotation":
        _navigate(st.session_state.passages)
        _guidelines()
        _render_passage()
    else:
        _source_review()
    _exports(errors)
    if errors:
        with st.expander("Validation errors"):
            for error in errors:
                st.write(error)


if __name__ == "__main__":
    main()
else:
    main()
