"""Verified local artifacts for Gate 9. No search client, model or production imports."""
from __future__ import annotations

import csv
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import yaml

TASK2 = Path(__file__).resolve().parents[1]
KG = TASK2.parent
REPO = KG.parents[1]
T1 = KG / 'task1'
PINS = {
    'data/top10/top10_suppliers.csv': '437722abb1fd271af1d2410dccaf9abc0c2af3610b631fa15f93f80bdb7d4d56',
    'data/top10/top10_manifest.json': '6f7cf1352209d34ab1aee8d221851e36b21a54e7beecfc21014ab384a6f6bdce',
}
PREDICTIONS = {
    'a': '774d8d5826dcb90c60581d0879eccadc2323da4620a5cb95f05a91e01c653b64',
    'b': '21c3c984a3bdefd8b31769c02d7b2e46cb64e6409005ff783dc054974aeb8636',
    'c': 'e5f49d9de0441b4232ec32428c81aaf0dfb8a956f41596c91c5899131e2ec764',
}
T1_MANIFEST_SHA = '8aa3b1ea87499ccd9ab014f0569269d0890cd6f54cc09aea66f2416f01737c83'


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines() if line.strip()]


def read_csv(path):
    with Path(path).open(encoding='utf-8', newline='') as handle:
        return list(csv.DictReader(handle))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def snapshot_key(root=TASK2):
    directories = ['data/top10', 'data/web', 'data/web_v2', 'data/identity_final', 'data/corpus', 'data/extraction_v2', 'graph', 'results', 'config']
    return tuple((str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns)
                 for folder in directories for p in sorted((root / folder).rglob('*')) if p.is_file())


@dataclass
class Catalogue:
    root: Path
    manifest: dict
    t1_manifest: dict
    top10: list
    identity: list
    identity_evidence: list
    passages: dict
    pages: dict
    development_ids: set
    evaluation_ids: set
    claims: list
    nodes: dict
    edges: dict
    q4: list
    q5: list
    links: list
    methods: dict
    comparison: dict
    discovery: dict
    corpus_stats: dict
    model: dict
    config: dict
    regression: dict
    validation: dict

    def visible_claims(self, inn=None, frozen=False):
        return [r for r in self.claims if (inn is None or r['inn'] == inn)
                and (frozen or r['passage_id'] in self.development_ids)]

    def supplier(self, inn):
        return next(r for r in self.identity if r['inn'] == inn)

    def result_table(self, question):
        # Raw Q4 aggregates contain held-out spans. Downloads deliberately omit them.
        rows = self.q4 if question == 'Q4' else self.q5
        return [{k: v for k, v in r.items() if k not in {'evidence_spans', 'source_urls'}} for r in rows]


def load_catalogue(root=TASK2):
    root = Path(root)
    t1 = root.parent / 'task1'
    for name, sha in PINS.items():
        check(digest(root/name) == sha, f'Frozen Top 10 hash mismatch: {name}')
    check(digest(t1/'graph/graph_manifest.json') == T1_MANIFEST_SHA, 'Task 1 manifest hash mismatch')
    manifest = read_json(root/'graph/graph_manifest.json')
    for name, sha in manifest['outputs'].items():
        check(Path(name).name == name and digest(root/'graph'/name) == sha, f'Gate 7 hash mismatch: {name}')
    check(digest(root/'data/identity_final/identity_manifest.json') == manifest['identity_manifest_sha256'], 'Identity manifest changed')
    check(digest(root/'data/corpus/corpus_manifest.json') == manifest['corpus_manifest_sha256'], 'Corpus manifest changed')
    top10 = read_csv(root/'data/top10/top10_suppliers.csv')
    identity = read_csv(root/'data/identity_final/supplier_outcomes.csv')
    check(len(top10) == len({r['inn'] for r in top10}) and [r['inn'] for r in identity] == [r['inn'] for r in top10], 'Supplier identity/rank coverage mismatch')
    split = read_json(root/'evaluation/split_manifest.json')
    dev = {r['passage_id'] for r in split['passages'] if r['split'] == 'development'}
    evaluation = {r['passage_id'] for r in split['passages'] if r['split'] == 'evaluation'}
    check(not dev & evaluation, 'Evaluation split overlaps development')
    passages = {r['passage_id']: r for r in read_jsonl(root/'data/corpus/passages.jsonl')}
    check(dev | evaluation == set(passages), 'Corpus split does not cover saved passages')
    for pid, row in passages.items():
        check(hashlib.sha256(row['text'].encode()).hexdigest() == row['passage_sha256'], f'Passage text hash mismatch: {pid}')
    nodes = {kind: read_csv(root/'graph'/filename) for kind, filename in {
        'SupplierRole':'nodes_supplier_roles.csv', 'ProductConcept':'nodes_product_concepts.csv',
        'TextPassage':'nodes_text_passages.csv','WebPage':'nodes_web_pages.csv'}.items()}
    claims = read_jsonl(root/'graph/evidence_claims.jsonl')
    nodes['EvidenceClaim'] = claims
    edges = {kind: read_csv(root/'graph'/filename) for kind, filename in {
        'HAS_ROLE':'relationships_has_role.csv', 'HAS_PRODUCT_EVIDENCE':'relationships_has_product_evidence.csv',
        'SUPPORTS':'relationships_supports.csv','MAPPED_TO':'relationships_mapped_to.csv'}.items()}
    ids = {kind: {r['node_id'] for r in rows} for kind, rows in nodes.items()}
    ids['Supplier'] = {r['supplier_node_id'] for r in top10}
    ids['OKPD2Category'] = {r['node_id'] for r in read_csv(t1/'graph/nodes_okpd2_categories.csv')}
    by_fact = {r['fact_id']: r for r in claims}
    for kind, rows in nodes.items():
        check(len(ids[kind]) == len(rows), f'Duplicate IDs: {kind}')
        check(len(rows) == manifest['statistics']['nodes_by_type'][kind], f'Node count mismatch: {kind}')
    for claim in claims:
        passage = passages[claim['passage_id']]
        check(claim['supplier_node_id'] == passage['supplier_node_id'] and claim['inn'] == passage['inn'], 'Cross-supplier claim')
        check(passage['text'][int(claim['start']):int(claim['end'])] == claim['evidence_span'], 'Invalid claim evidence span')
    for kind, rows in edges.items():
        check(len(rows) == manifest['statistics']['relationships_by_type'][kind], f'Edge count mismatch: {kind}')
        check(len({r['edge_id'] for r in rows}) == len(rows), f'Duplicate edge IDs: {kind}')
        for row in rows:
            check(row['source_id'] in ids[row['source_type']] and row['target_id'] in ids[row['target_type']], f'Orphan edge: {kind}')
            claim = by_fact[row['fact_id']]
            check(row['supplier_node_id'] == claim['supplier_node_id'] and row['passage_id'] == claim['passage_id'], 'Cross-supplier edge provenance')
            if kind == 'SUPPORTS':
                check(row['target_id'] == claim['node_id'], 'SUPPORTS target differs from claim node')
    regression = read_json(root/'results/before_after_comparison.json')
    for name, record in regression['q1_q3'].items():
        check(digest(t1/'results'/f'{name}_results.csv') == record['saved_sha256'] == record['recomputed_sha256'], 'Historical results changed')
    methods = {name: [r for r in read_jsonl(root/'data/extraction_v2'/filename) if r['passage_id'] in dev]
               for name, filename in {'A':'baseline_predictions.jsonl','B':'morphology_predictions.jsonl','C':'transformer_predictions.jsonl'}.items()}
    links = [r for r in read_jsonl(root/'data/extraction_v2/category_links.jsonl') if r['passage_id'] in dev]
    return Catalogue(root, manifest, read_json(t1/'graph/graph_manifest.json'), top10, identity,
        read_jsonl(root/'data/identity_final/identity_evidence.jsonl'), passages,
        {r['page_id']:r for r in read_jsonl(root/'data/corpus/pages.jsonl')}, dev, evaluation, claims, nodes, edges,
        read_csv(root/'results/q4_results.csv'), read_csv(root/'results/q5_results.csv'), links, methods,
        read_json(root/'data/extraction_v2/development_comparison.json'), read_json(root/'data/web_v2/comparison.json'),
        read_json(root/'data/corpus/corpus_statistics.json'), read_json(root/'data/extraction_v2/model_manifest.json'),
        yaml.safe_load((root/'config/extraction_v2.yaml').read_text()), regression,
        {'status':'passed', 'graph_hashes_verified':len(manifest['outputs']), 'supplier_attribution':'validated per fact ID',
         'q1_q3_saved_hashes':'match regression report', 'display':'development evidence only until validated gold freeze'})


def evaluation_status(data, workspace=None):
    """Fresh on each rerun: never parse or expose held-out predictions."""
    workspace = Path(workspace or data.root/'evaluation/annotation_workspace')
    session_path = workspace/'session.json'
    session = read_json(session_path) if session_path.exists() else {}
    entries = session.get('passages', {})
    completed = sum(entries.get(pid, {}).get('work_status') in {'with_facts','no_relevant_facts'} for pid in data.evaluation_ids)
    source_rows = read_csv(data.root/'evaluation/v2/source_review_results.csv')
    reviewed = sum(bool(session.get('source_review', {}).get(r['fact_id'], {}).get('review_decision') or r.get('review_decision')) for r in source_rows)
    frozen = False
    gold_path, freeze_path = workspace/'gold_annotations.jsonl', workspace/'gold_manifest.json'
    if gold_path.exists() and freeze_path.exists():
        manifest, rows = read_json(freeze_path), read_jsonl(gold_path)
        frozen = (manifest.get('status') == 'HUMAN_GOLD_FROZEN' and manifest.get('human_confirmation') is True
                  and manifest.get('gold_sha256') == digest(gold_path) and len(rows) == len(data.evaluation_ids)
                  and {r.get('passage_id') for r in rows} == data.evaluation_ids
                  and all(r.get('annotation_status') == 'completed' and r.get('annotator') and r.get('annotation_date')
                          and r.get('russian_text') == data.passages[r['passage_id']]['text'] for r in rows))
    if frozen:
        # A hash alone is insufficient: reuse the annotation schema validator before unlocking held-out views.
        try:
            from coursework.supplier_radar_kg.task2.evaluation.annotation_app.workbench import gold_is_frozen,load_blind_passages,load_taxonomy
            frozen = gold_is_frozen(workspace,load_blind_passages(),load_taxonomy())
        except (ImportError,OSError,ValueError,KeyError):
            frozen = False
    metric_path = data.root/'evaluation/final/metrics.json'
    metrics = read_json(metric_path) if metric_path.exists() else read_json(data.root/'evaluation/v2/metrics.json')
    ready = frozen and metrics.get('status') == 'READY' and metrics.get('gold_sha256') == digest(gold_path)
    availability = {method.upper(): (data.root/'evaluation/v2'/f'predictions_method_{method}.jsonl').is_file()
                    and digest(data.root/'evaluation/v2'/f'predictions_method_{method}.jsonl') == sha for method, sha in PREDICTIONS.items()}
    return {'status': 'READY' if ready else 'AWAITING_HUMAN_ANNOTATION', 'completed':completed, 'total':len(data.evaluation_ids),
            'source_reviewed':reviewed, 'source_total':len(source_rows), 'gold_frozen':frozen,
            'prediction_packages':availability, 'metrics':metrics if ready else None}


def frame(rows):
    result = pd.DataFrame(rows)
    for column in result:
        result[column] = result[column].map(lambda v: json.dumps(v,ensure_ascii=False,sort_keys=True) if isinstance(v,(dict,list)) else v)
    return result


def csv_bytes(rows):
    return frame(rows).to_csv(index=False,lineterminator='\n').encode('utf-8')
