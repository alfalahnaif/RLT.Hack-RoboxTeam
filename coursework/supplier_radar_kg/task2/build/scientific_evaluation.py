"""Frozen-package evaluation. No scores are produced without a validated human gold freeze."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

TASK2 = Path(__file__).resolve().parents[1]
APP = TASK2 / 'evaluation' / 'annotation_app'
sys.path.insert(0, str(APP))
import workbench
from evaluation_score import prf

PREDICTION_HASHES = {
    'a': '774d8d5826dcb90c60581d0879eccadc2323da4620a5cb95f05a91e01c653b64',
    'b': '21c3c984a3bdefd8b31769c02d7b2e46cb64e6409005ff783dc054974aeb8636',
    'c': 'e5f49d9de0441b4232ec32428c81aaf0dfb8a956f41596c91c5899131e2ec764',
}
TASKS = ['supplier_role', 'exact_product_span', 'normalized_concept', 'supplier_product_relation',
         'exact_category', 'hierarchical_category', 'supplier_attribution']


def jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def reference_status(rows, passages, catalog):
    """Use original text, exact coverage, supplier identity and the annotation schema."""
    expected = {p['passage_id']: p for p in passages}
    errors = []
    ids = [r.get('passage_id') for r in rows]
    if len(ids) != len(set(ids)) or set(ids) != set(expected):
        errors.append('Gold must cover every expected passage exactly once')
    session = workbench.empty_session(passages)
    for row in rows:
        pid = row.get('passage_id')
        if pid not in expected:
            continue
        for key in ['russian_text', 'supplier_node_id', 'inn', 'source_url']:
            if row.get(key) != expected[pid].get(key):
                errors.append(f'{pid}: original {key} changed')
        status = row.get('annotation_status')
        if status not in {'completed', 'unannotated'}:
            errors.append(f'{pid}: invalid annotation status')
        session['passages'][pid].update(row, work_status=(
            'with_facts' if row.get('facts') else 'no_relevant_facts') if status == 'completed' else 'unannotated')
    errors.extend(workbench.validate_session(session, passages, catalog))
    count = sum(r.get('annotation_status') == 'completed' for r in rows)
    return {'status': 'READY' if not errors and count == len(passages) else 'AWAITING_HUMAN_ANNOTATION',
            'valid': not errors and count == len(passages), 'errors': errors,
            'annotated_passages': count, 'unannotated_passages': len(passages) - count}


def _reference_records(rows):
    result, ambiguous = [], set()
    for row in rows:
        for fact in row.get('facts', []):
            span = (row['passage_id'], fact['start'], fact['end'])
            if fact.get('evidence_state') == 'ambiguous':
                ambiguous.add(span)
                continue
            if fact.get('evidence_state') != 'positive':
                continue
            result.append(dict(fact, passage_id=row['passage_id'], supplier_node_id=fact['supplier_node_id']))
    return result, ambiguous


def _prediction_records(packages):
    records, unresolved = [], 0
    for row in packages:
        links = {link['product_fact_id']: link for link in row.get('links', [])}
        for kind, field in [('role', 'roles'), ('product', 'products')]:
            for fact in row.get(field, []):
                if fact.get('status') != 'ACCEPTED' or fact.get('fact_state') != 'STATED':
                    continue
                link = links.get(fact['fact_id'], {})
                code = link.get('code', '') if link.get('decision') == 'INFERRED' else ''
                if kind == 'product' and not code:
                    unresolved += 1
                records.append({**fact, 'passage_id': row['passage_id'], 'supplier_node_id': row['supplier_node_id'],
                    'fact_type': kind, 'role_label': fact['label'] if kind == 'role' else '',
                    'normalized_concept': fact.get('normalized') or fact['label'], 'okpd2_code': code,
                    'relation': fact.get('relation', '') if fact.get('relation_state') == 'STATED' else ''})
    return records, unresolved


def _keys(records, task):
    output = set()
    for fact in records:
        pid, supplier = fact['passage_id'], fact['supplier_node_id']
        base = (pid, supplier, fact['start'], fact['end'])
        kind = fact['fact_type']
        if task == 'supplier_role' and kind == 'role' and fact.get('role_label'):
            output.add((pid, supplier, fact['role_label']))
        elif task == 'exact_product_span' and kind == 'product':
            output.add(base + (fact['span'],))
        elif task == 'normalized_concept' and kind == 'product':
            output.add(base + (fact['normalized_concept'].casefold().strip(),))
        elif task == 'supplier_product_relation' and kind == 'product' and fact.get('relation'):
            output.add(base + (fact['relation'],))
        elif task in {'exact_category', 'hierarchical_category'} and kind == 'product' and fact.get('okpd2_code'):
            output.add(base + (fact['okpd2_code'],))
        elif task == 'supplier_attribution':
            output.add((pid, fact['start'], fact['end'], supplier))
    return output


def _hierarchy_pairs(pred, gold):
    pairs, used = [], set()
    for left in sorted(pred):
        candidates = [right for right in sorted(gold) if right not in used and left[:-1] == right[:-1]
                      and (left[-1] == right[-1] or left[-1].startswith(right[-1] + '.') or right[-1].startswith(left[-1] + '.'))]
        if candidates:
            right = min(candidates, key=lambda value: (value[-1] != left[-1], abs(len(value[-1]) - len(left[-1])), value))
            used.add(right)
            pairs.append((left, right))
    return pairs


def score_packages(packages, references):
    """Pure evaluation, also usable on synthetic fixtures without writing research artifacts."""
    gold, ambiguous = _reference_records(references)
    source = {r['passage_id']: r for r in references}
    count = len(source)
    methods, errors = {}, []
    for method, package in packages.items():
        if {r['passage_id'] for r in package} != set(source) or len(package) != count:
            raise ValueError('Every method must cover the identical passage set')
        pred, unresolved = _prediction_records(package)
        # Uncertain human judgements are unscorable, not negative labels.
        pred = [f for f in pred if (f['passage_id'], f['start'], f['end']) not in ambiguous]
        methods[method] = {}
        for task in TASKS:
            p, g = _keys(pred, task), _keys(gold, task)
            matches = _hierarchy_pairs(p, g) if task == 'hierarchical_category' else [(key, key) for key in p & g]
            matched_p, matched_g = {a for a, _ in matches}, {b for _, b in matches}
            stats = prf(len(matches), len(p - matched_p), len(g - matched_g))
            covered = len({key[0] for key in p})
            stats.update(checked_records=count, correct_links=len(matches), unresolved_links=unresolved if 'category' in task else None,
                coverage=covered / count if count else None, abstention_rate=1-covered/count if count else None,
                ambiguous_reference_facts=len(ambiguous), matching='hierarchical compatibility (secondary)' if task == 'hierarchical_category' else 'exact',
                limitation='Fact attribution is not independent legal company-name matching.' if task == 'supplier_attribution' else '')
            methods[method][task] = stats
            for kind, keys in [('false_positive', p-matched_p), ('false_negative', g-matched_g)]:
                for key in sorted(keys):
                    row = source[key[0]]
                    errors.append({'method': method, 'task': task, 'error': kind, 'key': list(key),
                        'passage_id': key[0], 'russian_text': row['russian_text'], 'source_url': row['source_url']})
    comparison = []
    for first, second in [('a','b'), ('b','c'), ('a','c')]:
        if first not in methods or second not in methods:
            continue
        for task in TASKS:
            a, b = methods[first][task]['f1'], methods[second][task]['f1']
            comparison.append({'comparison': first.upper()+' vs '+second.upper(), 'task': task,
                'first_f1': a, 'second_f1': b, 'f1_delta': b-a if a is not None and b is not None else None})
    return {'status': 'READY', 'methods': methods, 'comparisons': comparison}, errors


def run(gold, output):
    passages, catalog = workbench.load_blind_passages(), workbench.load_taxonomy()
    if not workbench.gold_is_frozen(gold.parent, passages, catalog) or gold.name != 'gold_annotations.jsonl':
        return {'status': 'AWAITING_HUMAN_ANNOTATION', 'metrics': None, 'reason': 'Complete, validate and freeze genuine human annotations first.'}
    references = jsonl(gold)
    status = reference_status(references, passages, catalog)
    if not status['valid']:
        raise ValueError(status['errors'])
    packages = {}
    for method, expected in PREDICTION_HASHES.items():
        path = TASK2/'evaluation'/'v2'/f'predictions_method_{method}.jsonl'
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('Frozen prediction hash mismatch')
        packages[method] = jsonl(path)
    metrics, errors = score_packages(packages, references)
    metrics['gold_sha256'] = hashlib.sha256(gold.read_bytes()).hexdigest()
    metrics['scope'] = '87 held-out passages; same two suppliers as development. Not an unseen-supplier study.'
    output.mkdir(parents=True, exist_ok=True)
    workbench.atomic_write(output/'metrics.json', json.dumps(metrics, ensure_ascii=False, sort_keys=True, indent=2)+'\n')
    workbench.write_jsonl(output/'error_analysis.jsonl', errors)
    with (output/'method_comparison.csv').open('w', encoding='utf-8', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['comparison','task','first_f1','second_f1','f1_delta'], lineterminator='\n')
        writer.writeheader(); writer.writerows(metrics['comparisons'])
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--gold', type=Path, default=workbench.WORK/'gold_annotations.jsonl')
    parser.add_argument('--output-dir', type=Path, default=TASK2/'evaluation'/'final')
    args = parser.parse_args()
    if args.output_dir.resolve() == (TASK2/'evaluation'/'v2').resolve() or (TASK2/'evaluation'/'v2').resolve() in args.output_dir.resolve().parents:
        parser.error('Frozen v2 artifacts must remain unchanged')
    result = run(args.gold, args.output_dir)
    print(json.dumps({'status': result['status'], 'scores_written': result['status']=='READY'}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
