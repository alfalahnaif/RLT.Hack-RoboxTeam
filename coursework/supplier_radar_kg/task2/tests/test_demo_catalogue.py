"""Gate 9 uses real saved artifacts and isolated UI state; no research experiments rerun."""
from pathlib import Path
import sys
import json
import hashlib

import pytest

REPO=Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:sys.path.insert(0,str(REPO))
from coursework.supplier_radar_kg.task2.demo.data_loader import (
    load_catalogue,evaluation_status,csv_bytes,read_csv)
from coursework.supplier_radar_kg.task2.demo.visualization import Neighborhood,neighborhood,graph_dot


@pytest.fixture(scope='module')
def catalogue():
    return load_catalogue()


def test_actual_artifact_counts_and_questions(catalogue):
    assert len(catalogue.top10)==10
    assert len(catalogue.passages)==173
    assert len(catalogue.development_ids)==86 and len(catalogue.evaluation_ids)==87
    assert catalogue.manifest['statistics']['enriched_nodes']==79143
    assert catalogue.manifest['statistics']['enriched_relationships']==178568
    assert len(catalogue.q4)==len(catalogue.q5)==10
    assert sum(r['outcome']!='UNRESOLVED_WEB_EVIDENCE' for r in catalogue.q5)==2
    assert sum(r['role_labels']=='GENERAL_SUPPLIER' for r in catalogue.q4)==2
    assert [r['inn'] for r in catalogue.q4]==[r['inn'] for r in catalogue.top10]


def test_evidence_is_development_only_and_exact(catalogue):
    for claim in catalogue.visible_claims():
        assert claim['passage_id'] in catalogue.development_ids
        original=catalogue.passages[claim['passage_id']]
        assert original['text'][int(claim['start']):int(claim['end'])]==claim['evidence_span']
        assert original['supplier_node_id']==claim['supplier_node_id']
        assert original['inn']==claim['inn']
    assert all(r['passage_id'] in catalogue.development_ids for r in catalogue.links)
    assert all(r['passage_id'] in catalogue.development_ids for rows in catalogue.methods.values() for r in rows)


def test_downloads_do_not_leak_heldout_spans(catalogue):
    import csv,io
    for question in ['Q4','Q5']:
        payload=csv_bytes(catalogue.result_table(question))
        rows=list(csv.DictReader(io.StringIO(payload.decode())))
        assert len(rows)==10
        assert rows[0]['inn']==catalogue.top10[0]['inn']
        assert 'evidence_spans' not in rows[0]
        assert 'source_urls' not in rows[0]
        assert not any(pid.encode() in payload for pid in catalogue.evaluation_ids)


def test_graph_edges_and_mapping_stay_with_supplier(catalogue):
    for supplier in catalogue.top10:
        for mode in ['Web-derived knowledge','Evidence provenance','Product category linking']:
            view=neighborhood(catalogue,supplier['inn'],mode=mode,limit=4)
            for edge in view.edges:
                assert edge['source_id'] in view.nodes and edge['target_id'] in view.nodes
                if not edge['reference']:
                    assert edge['supplier_node_id']==supplier['supplier_node_id']
                    assert edge['passage_id'] in catalogue.development_ids
            for node in view.nodes.values():
                if node['node_type']=='EvidenceClaim':assert node['inn']==supplier['inn']
            assert 'digraph G' in graph_dot(view)
    overview=neighborhood(catalogue,'7811756312',mode='Web-derived knowledge',limit=2)
    assert {'SupplierRole','ProductConcept'} <= {n['node_type'] for n in overview.nodes.values()}
    mapped=neighborhood(catalogue,'7811756312',mode='Product category linking')
    assert any(e.get('fact_state')=='INFERRED' and e.get('relation')=='MENTIONS_PRODUCT' for e in mapped.edges)
    labels=Neighborhood()
    labels.node('lot','ProcurementLot',{'lot_id':'actual-lot-id','customer_inn':'customer-inn'})
    labels.node('item','ProcurementItem',{'lot_id':'actual-lot-id','product_name_raw':'Original product description'})
    assert 'ProcurementLot\\nactual-lot-id' in graph_dot(labels)
    assert 'ProcurementItem\\nOriginal product description' in graph_dot(labels)
    other=neighborhood(catalogue,'7806301091',mode='Product category linking')
    assert not other.edges  # shared printer concept never transfers the other supplier's mapping


def test_pending_state_never_becomes_zero_metrics(catalogue,tmp_path):
    status=evaluation_status(catalogue,workspace=tmp_path)
    assert status['metrics'] is None
    assert status['status']=='AWAITING_HUMAN_ANNOTATION'
    assert status['completed']==0 and status['total']==87
    assert all(status['prediction_packages'].values())
    # A spoofed READY progress file is not a human gold freeze.
    (tmp_path/'session.json').write_text(json.dumps({'passages':{pid:{'work_status':'with_facts'} for pid in catalogue.evaluation_ids}}))
    assert not evaluation_status(catalogue,workspace=tmp_path)['gold_frozen']


def test_task1_regression_hashes(catalogue):
    t1=catalogue.root.parent/'task1'
    for question,info in catalogue.regression['q1_q3'].items():
        assert hashlib.sha256((t1/'results'/f'{question}_results.csv').read_bytes()).hexdigest()==info['saved_sha256']==info['recomputed_sha256']


def test_all_eight_chapters_and_controls(monkeypatch,tmp_path):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv('SUPPLIER_RADAR_ANNOTATION_WORKSPACE',str(tmp_path/'annotation'))
    app=AppTest.from_file(str(REPO/'coursework/supplier_radar_kg/task2/demo/app.py'),default_timeout=120).run()
    assert not app.exception
    assert len(app.sidebar.radio[0].options)==8
    assert app.sidebar.radio[0].value==0
    for index in range(8):
        app.sidebar.radio[0].set_value(index).run()
        assert not app.exception,f'Chapter {index+1}: {app.exception}'
        assert app.title
        if index==4:
            for view in ['Historical evidence','Web-derived knowledge','Evidence provenance','Product category linking','Combined evidence']:
                app.selectbox(key='graph_view').set_value(view).run()
                assert not app.exception
        if index==5:
            assert len(app.dataframe[0].value)==10
            app.selectbox(key='q4_supplier').set_value('7811756312').run()
            assert not app.exception
        if index==6:
            assert len(app.dataframe[0].value)==10
            app.radio(key='q5_scope').set_value('Qualifying suppliers').run()
            assert not app.exception
            assert len(app.dataframe[0].value)==2
    texts='\n'.join(str(e.value) for kind in ['markdown','info','caption'] for e in app.get(kind))
    assert 'Scientific evaluation is awaiting completion of human reference annotations.' in texts
    assert 'predictions_method_' not in texts
    assert not (tmp_path/'annotation').exists()
