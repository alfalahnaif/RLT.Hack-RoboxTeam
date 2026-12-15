# Blind annotation workbench

This screen is separate from the Task 1 catalogue. It reads the 87 held-out passages and the official OKPD2 titles. It does not read Method A, B, or C predictions.

## Launch

From the repository root, after installing the workbench dependency into the Task 2 environment:

```sh
coursework/supplier_radar_kg/task2/.venv/bin/python -m pip install -r coursework/supplier_radar_kg/task2/evaluation/annotation_app/requirements.txt
coursework/supplier_radar_kg/task2/.venv/bin/python -m streamlit run coursework/supplier_radar_kg/task2/evaluation/annotation_app/app.py --server.headless true --server.address 127.0.0.1 --server.port 8502 --browser.gatherUsageStats false
```

## How to annotate

1. Enter your name in the sidebar.
2. Read the Russian text. A translation box is optional and is not evidence.
3. Leave the passage `Unannotated` until you have judged it.
4. Choose `Annotated with facts` and add one fact per span, or choose `Annotated with no relevant facts` when the passage has none.
5. Choose `Requires further review` when you are not ready to decide. That passage stays incomplete.
6. Press `Save passage`. Saving writes `evaluation/annotation_workspace/session.json` and keeps a backup. The blank templates in `evaluation/v2/` are not overwritten.

Official codes are listed in code order. Nothing in the list is a model recommendation. A confident or broad code is stored only when you select it. Ambiguous, unresolved, and out-of-scope decisions leave the code blank.

## Export

`Save draft` writes `evaluation/annotation_workspace/draft_annotations.jsonl`.

`Export validated gold` stays disabled while any passage is incomplete or any fact fails validation. After you confirm a complete session, it writes `evaluation/annotation_workspace/gold_annotations.jsonl`. It does not replace `evaluation/v2/gold_annotations.jsonl` and it does not calculate scores.

When that workspace gold file is the annotation you intend to score, copy it onto `evaluation/v2/gold_annotations.jsonl` and run:

```sh
python3 coursework/supplier_radar_kg/task2/build/18_validate_annotations.py
python3 coursework/supplier_radar_kg/task2/build/19_score_evaluation.py
python3 coursework/supplier_radar_kg/task2/build/20_analyze_results.py
```

Until that copy is made, the evaluation status remains `AWAITING_HUMAN_ANNOTATION`.

## Source review

Source review is a second mode. Records whose passage is one of the 87 held-out passages stay hidden until every blind passage is completed. Decisions are not filled in for you. The export is `evaluation/annotation_workspace/source_review_export.csv`. The original source-review file stays unchanged.
