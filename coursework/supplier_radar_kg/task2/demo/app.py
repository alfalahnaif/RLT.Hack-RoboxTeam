"""Gate 9: read-only Task 2 catalogue over real, versioned evidence."""
from __future__ import annotations

import html
import json
from pathlib import Path
import sys

import pandas as pd
import streamlit as st

DEMO = Path(__file__).resolve().parent
REPO = DEMO.parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0,str(REPO))
from coursework.supplier_radar_kg.task2.demo.data_loader import (
    TASK2,T1,csv_bytes,evaluation_status,frame,load_catalogue,snapshot_key)
from coursework.supplier_radar_kg.task2.demo.visualization import COLORS,flow_dot,graph_dot,neighborhood

CHAPTERS = ['Task 2 Overview','Frozen Top 10 and Website Discovery','Website Identity Verification and Corpus',
            'Russian NLP, Fuzzy Matching and Transformer','Enriched Knowledge Graph Explorer',
            'Q4: Supplier Roles','Q5: Combined Evidence','Final Results, Evaluation and Conclusions']
Q4 = 'Among the Top 10 suppliers with the strongest historical evidence in the selected category, which can be identified as manufacturers, distributors, or general suppliers from information published on their verified websites?'
Q5 = 'Which of the Top 10 suppliers have both historical procurement evidence for the target category and current product or company-role evidence on their verified websites?'
HYPOTHESES = {
    'H1 — Explainability':'A Knowledge Graph will make supplier relevance easier to explain because every result can be traced through suppliers, lots, items, OKPD2 categories and source records.',
    'H2 — Entity matching':'Context-aware entity matching combining Russian morphology, fuzzy similarity and Transformer embeddings will outperform exact normalized-name matching alone.',
    'H3 — Web enrichment':'Adding supplier roles and product evidence extracted from verified website text will enable questions that structured procurement records alone cannot answer.'}
BOUNDARY = 'Historical participation is lot-level evidence, not proof of completed delivery, current stock or manufacturing capability.'

st.set_page_config(page_title='Supplier Radar · Task 2',page_icon='◈',layout='wide')
st.markdown('<style>'+ (DEMO/'theme.css').read_text() +'</style>',unsafe_allow_html=True)


@st.cache_resource(show_spinner='Verifying saved coursework artifacts…')
def cached_catalogue(snapshot):
    return load_catalogue()


@st.cache_resource(show_spinner='Loading the verified historical graph…')
def historical_engine():
    from coursework.supplier_radar_kg.task1.demo.data_loader import load_graph
    from coursework.supplier_radar_kg.task1.demo.query_engine import QueryEngine
    return QueryEngine(load_graph())


try:
    data=cached_catalogue(snapshot_key())
    status=evaluation_status(data)
except (OSError,ValueError,KeyError) as error:
    st.error(f'Saved artifacts could not be verified: {error}')
    st.stop()
stats=data.manifest['statistics']
verified=[r for r in data.identity if r['outcome']=='VERIFIED_WEBSITE']
with st.sidebar:
    st.markdown('### ◈ Supplier Radar')
    st.caption('TASK 2 / VERIFIED WEB KNOWLEDGE\n\nMarwan M. Al-Falah')
    chapter=st.radio('Explore the catalogue',range(len(CHAPTERS)),format_func=lambda i:f'{i+1:02d}  {CHAPTERS[i]}',key='chapter')
    st.divider()
    st.caption(f"{len(verified)}/{len(data.top10)} verified supplier websites · OKPD2 {data.t1_manifest['selected_prefix']}")
    st.caption('Saved evidence · Offline Python queries')
    if not status['gold_frozen']:
        st.caption('Demonstration evidence: development split. Held-out predictions remain hidden.')


def heading(index,description):
    st.markdown(f'<div class="kicker">Task 2 / Chapter {index+1:02d}</div>',unsafe_allow_html=True)
    st.title(CHAPTERS[index])
    st.markdown('<p class="lede">'+html.escape(description)+'</p>',unsafe_allow_html=True)


def table(rows,**kwargs):
    st.dataframe(frame(rows),hide_index=True,width='stretch',**kwargs)


def pick_supplier(key,verified_only=False,prefer_verified=False):
    options=verified if verified_only else data.identity
    return st.selectbox('Supplier · search by INN or legal name',[r['inn'] for r in options],key=key,
        index=next((i for i,r in enumerate(options) if prefer_verified and r['outcome']=='VERIFIED_WEBSITE'),0),
        format_func=lambda inn:f"#{data.supplier(inn)['rank']} · {inn} · {data.supplier(inn).get('legal_or_business_name') or 'Unresolved public name'}")


def download(rows,name,key):
    st.download_button('Download '+name,csv_bytes(rows),file_name=name,mime='text/csv',key=key)


def source_link(url,label='Open saved source URL'):
    if url.startswith(('https://','http://')):
        st.markdown(f'[{label}]({url})')


def evidence_panel(inn,key,kind=None):
    claims=[r for r in data.visible_claims(inn,status['gold_frozen']) if kind is None or r['kind']==kind]
    if not claims:
        st.info('No visible verified-website evidence for this supplier. Unresolved does not mean a negative finding.')
        return
    selected=st.selectbox('Evidence record',range(len(claims)),key=key,
        format_func=lambda i:f"{claims[i]['kind']} · {claims[i].get('relation') or claims[i]['label']} · {claims[i]['evidence_span']}")
    claim=claims[selected]
    passage=data.passages[claim['passage_id']]
    st.markdown('**Original Russian passage**')
    st.text(passage['text'])
    a,b=st.columns(2)
    a.write('**Exact evidence:** '+claim['evidence_span'])
    a.write('**Relation:** '+(claim.get('relation') or claim['label']))
    b.write('**Fact state:** '+claim['fact_state'])
    b.write('**Review:** '+claim['review_status'])
    source_link(claim['source_url'])
    with st.expander('Stable IDs, offsets and provenance'):
        st.json({k:claim[k] for k in ['node_id','fact_id','supplier_node_id','inn','passage_id','page_id','start','end',
            'evidence_span','method','rule_id','source_url','retrieval_timestamp_utc','page_sha256','passage_sha256','verification_method']})
    st.caption('SUPPORTS connects TextPassage → EvidenceClaim. The supplier edge carries the same fact_id; it is not evidence belonging to every supplier sharing a concept.')


def comparison_rows():
    names={'baseline':'A · Official-title matching','morphology':'B · Morphology + context + fuzzy','transformer':'C · B + E5 ranking'}
    return [{'Method':title,'Candidates':data.comparison[key]['links'],'Inferred':data.comparison[key]['inferred'],
        'Ambiguous':data.comparison[key]['ambiguous'],'Unresolved':data.comparison[key]['unresolved']} for key,title in names.items()]


def visible_relation_rows():
    rows=[]
    for result in data.result_table('Q5'):
        relations={c.get('relation') for c in data.visible_claims(result['inn'],status['gold_frozen']) if c['kind']=='product'}
        rows.append(dict(result,displayed_sales='SELLS_PRODUCT' in relations,displayed_supply='SUPPLIES_PRODUCT' in relations,
                         displayed_service='SERVICES_PRODUCT' in relations,displayed_refill='REFILLS_PRODUCT' in relations,
                         displayed_mention='MENTIONS_PRODUCT' in relations))
    return rows


@st.fragment(run_every='10s')
def evaluation_panel():
    current=evaluation_status(data)
    a,b,c=st.columns(3)
    a.metric('Human passages completed',f"{current['completed']}/{current['total']}")
    b.metric('Human source reviews',f"{current['source_reviewed']}/{current['source_total']}")
    c.metric('Frozen method packages',sum(current['prediction_packages'].values()))
    if current['metrics'] is None:
        st.info('Scientific evaluation is awaiting completion of human reference annotations.')
        st.caption('Precision, Recall and F1 are unavailable. Blank annotations and model abstentions are not negative human labels.')
    else:
        st.success('Validated human reference evaluation is available.')
        metrics=current['metrics']
        rows=[dict(Method=method,Task=task,**values) for method,tasks in metrics.get('methods',{}).items() for task,values in tasks.items()]
        if rows:table(rows)
        else:st.json(metrics)
        if metrics.get('comparisons'):table(metrics['comparisons'])
        errors_path=data.root/'evaluation/final/error_analysis.jsonl'
        if errors_path.exists():
            from coursework.supplier_radar_kg.task2.demo.data_loader import read_jsonl
            errors=read_jsonl(errors_path)
            if errors:table(errors[:50])
            else:st.write('No error records were written for this scored reference set.')
    with st.expander('Evaluation integrity and scope'):
        st.json({k:v for k,v in current.items() if k!='metrics'})
        st.write('The held-out sample contains the same two companies as development. It is not an unseen-company generalization study. The original target was approximately 100 human-checked passages; the actual held-out set is retained without duplication.')


if chapter==0:
    heading(0,'Structured procurement history meets verified Russian website evidence in one explainable Knowledge Graph.')
    st.caption('Marwan M. Al-Falah · Supplier Radar — An Explainable Procurement Knowledge Graph for Supplier Discovery and Market Intelligence')
    columns=st.columns(3)
    for col,label,value in zip(columns,['Frozen suppliers','Verified websites','Website coverage'],[len(data.top10),len(verified),f'{len(verified)/len(data.top10):.0%}']):col.metric(label,value)
    columns=st.columns(3)
    for col,label,value in zip(columns,['Russian passages','Enriched nodes','Enriched relationships'],[len(data.passages),stats['enriched_nodes'],stats['enriched_relationships']]):col.metric(label,f'{value:,}')
    st.write('Procurement analysts need to know why a supplier is relevant. Task 1 connects suppliers, customers, lots, items and categories. Task 2 adds the supplier’s own website statements while keeping legal identity, exact evidence and uncertainty visible.')
    stages={'Historical Procurement Data':'The frozen 2024–2025 category subset is the historical foundation.',
        'Task 1 Knowledge Graph':'Stable canonical identities and four explicit historical relationships.',
        'Frozen Top 10':'Suppliers are ranked by distinct lots before any website search.',
        'Brave Search':'Saved candidate discovery only; a search snippet is not factual evidence.',
        'Website Identity Verification':'Match the operator to the same frozen supplier identity.',
        'Russian Web Corpus':'Preserve original text, URLs, source hashes and split membership.',
        'NLP and Transformer':'Saved morphology, context, fuzzy matching and multilingual E5 outputs.',
        'Entity Linking':'Candidate taxonomy links remain inferred or unresolved.',
        'Task 2 Graph Enrichment':'Add claims to the existing Supplier nodes.',
        'Q4 and Q5':'Inspect roles and combined historical/web evidence with limitations.'}
    chosen=st.selectbox('Explore the research workflow',list(stages),key='architecture_stage')
    index=list(stages).index(chosen)
    st.graphviz_chart(flow_dot(list(stages)[max(0,index-1):min(len(stages),index+2)],chosen),width='stretch')
    st.write(stages[chosen])
    with st.expander('Complete workflow'):
        st.graphviz_chart(flow_dot(list(stages)),width='stretch')
    left,right=st.columns(2)
    with left:
        st.subheader('Research hypotheses')
        for title,text in HYPOTHESES.items():
            with st.expander(title):st.write(text)
    with right:
        st.subheader('Two new questions')
        st.markdown('**Q4 — Supplier roles**');st.write(Q4)
        st.markdown('**Q5 — Combined evidence**');st.write(Q5)
    st.caption(BOUNDARY)

elif chapter==1:
    heading(1,'The historical sample was fixed before website discovery. Unresolved suppliers remain in the sample.')
    combined=[]
    for supplier in data.top10:
        identity=data.supplier(supplier['inn'])
        combined.append({**supplier,**{k:identity[k] for k in ['legal_or_business_name','verified_website','outcome','verification_method']}})
    search=st.text_input('Search supplier INN or legal name',key='top10_search')
    shown=[r for r in combined if not search or search.casefold() in (r['inn']+' '+r['legal_or_business_name']).casefold()]
    table([{k:v for k,v in r.items() if k not in ['supporting_lot_ids','relevant_okpd2_codes']} for r in shown])
    chart=pd.DataFrame([{'Supplier INN':r['inn'],'Distinct historical lots':int(r['distinct_relevant_lot_count'])} for r in shown])
    if not chart.empty:st.bar_chart(chart,x='Supplier INN',y='Distinct historical lots',color='#167d8d')
    st.write('Ranking: distinct relevant lots descending; latest relevant lot date descending; INN string ascending. Winning counts, item-row counts and website availability never determine sample membership.')
    st.subheader('Discovery progression')
    rows=[]
    for name,key in [('Gate 4','gate4'),('Gate 4B','gate4b')]:
        measured=data.discovery[key]
        rows.append({'Stage':name,'API calls':measured['api_calls'],'Search hits':measured['search_hits'],
                     'Page fetches':measured['http_fetches'],'Verified websites':measured['verified_official_websites']})
    table(rows)
    measured=st.selectbox('Compare discovery effort',['API calls','Search hits','Page fetches'],key='discovery_metric')
    st.bar_chart(pd.DataFrame(rows),x='Stage',y=measured,color='#167d8d')
    chart=pd.DataFrame([{'Stage':r['Stage'],'Verified websites':r['Verified websites']} for r in rows]+[{'Stage':'Final identity review','Verified websites':len(verified)}])
    st.bar_chart(chart,x='Stage',y='Verified websites',color='#167d8d')
    st.caption(f"Gate 4B retained {data.discovery['gate4b']['unique_urls']} unique URLs and {data.discovery['gate4b']['successful_page_snapshots']} successful page snapshots. Search coverage is not identity accuracy.")
    download(shown,'frozen_top10_catalogue.csv','download_top10')

elif chapter==2:
    heading(2,'A website becomes evidence only after its operator is connected to the correct supplier identity.')
    identity_tab,corpus_tab=st.tabs(['Identity verification','Russian corpus'])
    with identity_tab:
        inn=pick_supplier('identity_supplier',True)
        supplier=data.supplier(inn)
        a,b=st.columns(2)
        a.metric('Historical rank',supplier['rank']);b.metric('Historical lots',f"{int(supplier['distinct_relevant_lot_count']):,}")
        st.subheader(supplier['legal_or_business_name'])
        source_link(supplier['verified_website'],'Verified supplier website')
        st.write('**Verification method:** '+supplier['verification_method'])
        if supplier['verification_method']=='EXACT_OPERATOR_INN':
            st.write('The supplier’s own website publishes the exact operator INN. An unrelated customer or partner identifier would not qualify.')
        else:
            st.write('Saved sources connect the legal identity, INN, OGRN and company domain. Matching business contact information corroborates the chain. A similar name alone would remain unresolved.')
        records=[r for r in data.identity_evidence if r['inn']==inn]
        for i,row in enumerate(records):
            with st.expander(f"Identity source {i+1} · {row.get('method') or row.get('outcome')}",expanded=i==0):
                st.text(row.get('passage',''))
                source_link(row.get('source_url',''))
                st.json(row)
        with st.expander('Unresolved identities and rejected domains'):
            table([{k:r[k] for k in ['rank','inn','legal_or_business_name','candidate_domains','conflicting_inn','outcome','unresolved_reason']} for r in data.identity if r['outcome']!='VERIFIED_WEBSITE'])
            table([r for r in data.identity_evidence if r.get('conflicting_inn') or r.get('outcome')=='REJECTED'])
    with corpus_tab:
        columns=st.columns(4)
        for col,label,value in zip(columns,['Collected pages','Unique passages','Development passages','Reserved evaluation passages'],
                [data.corpus_stats['pages'],len(data.passages),len(data.development_ids),len(data.evaluation_ids)]):col.metric(label,value)
        st.caption(f"{data.corpus_stats['relevant_passages']} passages have preliminary keyword relevance. This is not a human gold label.")
        inn=pick_supplier('corpus_supplier',True)
        passages=[r for r in data.passages.values() if r['inn']==inn and (status['gold_frozen'] or r['passage_id'] in data.development_ids)]
        urls=sorted({r['final_url'] for r in passages})
        url=st.selectbox('Saved page',urls,key='corpus_page')
        options=[r for r in passages if r['final_url']==url]
        find=st.text_input('Find Russian text',key='corpus_find')
        options=[r for r in options if not find or find.casefold() in r['text'].casefold()]
        if options:
            selected=st.selectbox('Text passage',range(len(options)),format_func=lambda i:options[i]['passage_id'],key='corpus_passage')
            row=options[selected]
            st.text(row['text']);source_link(row['final_url'])
            st.caption(f"Saved retrieval: {row.get('retrieval_timestamp_utc','not recorded')} · Original Russian evidence")
            with st.expander('Passage metadata'):st.json({k:v for k,v in row.items() if k not in ['relevant','text']})
        else:st.info('No saved passage matches this search.')
        st.caption('Until human gold is frozen, this catalogue demonstrates the development split. It never displays held-out model predictions.')

elif chapter==3:
    heading(3,'Russian language processing, contextual extraction and semantic candidate ranking — with ambiguity preserved.')
    pipeline=['Russian text','Normalization','Morphology','Candidate extraction','Fuzzy matching','E5 embeddings','Context validation','Entity linking','Evidence-backed facts']
    selected=st.selectbox('Pipeline stage',pipeline,key='nlp_stage')
    index=pipeline.index(selected)
    st.graphviz_chart(flow_dot(pipeline[max(0,index-1):min(len(pipeline),index+2)],selected),width='stretch')
    notes={'Russian text':'Original saved website text remains the source of each span.', 'Normalization':'Preserve original spans while matching normalized Russian expressions.',
        'Morphology':'pymorphy3 links inflected Russian forms to lemmas. Method A also uses the shared lemmatization helper.',
        'Candidate extraction':'Methods B and C use the same mention-extraction rules. A product mention alone is not a sales relationship.',
        'Fuzzy matching':'RapidFuzz ranks lexical similarity. It is not proof of a factual supplier relationship.',
        'E5 embeddings':'The saved multilingual-e5-small run uses normalized 384-dimensional vectors on CPU, with query: and passage: prefixes.',
        'Context validation':'Maintenance, refilling, compatibility, third-party statements and negation need distinct semantics.',
        'Entity linking':'Official titles and historical phrases are separate resources. Historical wording is not an official inclusion or exclusion note.',
        'Evidence-backed facts':'Keep STATED source facts separate from INFERRED category links and UNRESOLVED diagnostics.'}
    st.write(notes[selected])
    thresholds=data.config['linking']
    table([{'RapidFuzz acceptance':thresholds['fuzzy_accept'],'RapidFuzz margin':thresholds['fuzzy_margin'],
            'E5 cosine threshold':thresholds['semantic_accept'],'E5 margin':thresholds['semantic_margin']}])
    with st.expander('Actual model execution and method details'):
        st.json(data.model)
        st.write('A: official-title baseline with shared lemmatization. B: morphology, context, historical terminology and fuzzy matching. C: B mention extraction plus E5 candidate ranking. Some fuzzy acceptance paths return before the E5 threshold is applied. TF-IDF is a separate similarity diagnostic, not an acceptance probability.')
    rows=comparison_rows();table(rows)
    st.bar_chart(pd.DataFrame(rows),x='Method',y=['Inferred','Ambiguous','Unresolved'],color=['#167d8d','#8b6b39','#7c8792'],stack=True)
    st.info('Method C did not increase accepted development category links compared with Method B. These counts are operational results, not Precision, Recall or F1. Similarity scores are not probabilities of factual correctness.')
    st.subheader('Inspect an actual development example')
    candidates=data.links
    chosen=st.selectbox('Saved product-linking decision',range(len(candidates)),key='nlp_example',
        format_func=lambda i:f"{candidates[i]['inn']} · {candidates[i]['evidence_span']} · {candidates[i]['decision']}")
    link=candidates[chosen];passage=data.passages[link['passage_id']]
    st.text(passage['text']);source_link(passage['final_url'])
    st.write(f"**Normalized concept:** {link['mention']} · **Relation:** {link.get('relation','')} · **Decision:** {link['decision']}")
    st.write('**Decision reason:** '+link.get('reason',''))
    a,b=st.columns(2)
    with a:
        st.markdown('**Saved fuzzy candidates**')
        if link.get('fuzzy_top'):table(link['fuzzy_top'])
        else:st.caption('No fuzzy candidate scores were stored for this decision.')
    with b:
        st.markdown('**Saved E5 candidates**')
        if link.get('e5_top'):table(link['e5_top'])
        else:st.caption('No E5 candidate scores were stored for this decision.')
    with st.expander('Compare saved mention outputs for A, B and C'):
        method=st.radio('Method',['A','B','C'],horizontal=True,key='nlp_method')
        records=[r for r in data.methods[method] if r['passage_id']==link['passage_id']]
        table([{k:r.get(k,'') for k in ['fact_id','label','span','normalized','relation','status','fact_state','start','end']} for r in records])
        st.caption('Only archived fields are shown. Per-candidate category score lists for A and B were not saved in these mention files; no missing scores are invented.')

elif chapter==4:
    heading(4,'Inspect a selected supplier’s real historical and web paths. No full-graph rendering or inferred supply edges.')
    inn=pick_supplier('graph_supplier',prefer_verified=True)
    mode=st.selectbox('Graph view',['Historical evidence','Web-derived knowledge','Combined evidence','Evidence provenance','Product category linking'],index=2,key='graph_view')
    limit=st.slider('Maximum displayed web claims',1,4,2,key='graph_limit')
    evidence=None
    if mode in {'Historical evidence','Combined evidence'}:
        engine=historical_engine()
        sid=next(r['supplier_node_id'] for r in data.top10 if r['inn']==inn)
        history,_=engine.relevant_history(supplier_id=sid)
        ids=sorted(history.lot_node_id.unique(),key=lambda value:engine.lots.loc[value,'lot_id'])
        lot=st.selectbox('Historical procurement lot',ids,key='graph_lot',format_func=lambda value:f"{engine.lots.loc[value,'lot_id']} · {engine.lots.loc[value,'publish_date']}")
        evidence=engine.evidence(sid,lot)
    view=neighborhood(data,inn,evidence,mode,limit,status['gold_frozen'])
    st.graphviz_chart(graph_dot(view),width='stretch')
    st.caption('Teal/navy/purple: structured entities. Rust/olive: web knowledge. Solid: stored relationship. Dashed: INFERRED MAPPED_TO. Dotted: an explicitly labelled stored property reference, not a new graph relationship.')
    if len(view.nodes)==1:st.info('No visible web path for this supplier and view. Unresolved records do not become accepted graph edges.')
    node=st.selectbox('Inspect graph node',list(view.nodes),key='graph_node',format_func=lambda key:view.nodes[key]['node_type']+' · '+key)
    properties=view.nodes[node]
    st.json({k:v for k,v in properties.items() if k not in ['supporting_lot_ids','relevant_okpd2_codes']})
    if 'supporting_lot_ids' in properties:
        with st.expander('Complete source properties and historical lot locators'):st.json(properties)
    with st.expander('Inspect relationship IDs and provenance references'):table(view.edges)
    diagnostics=[r for r in data.links if r['inn']==inn and r['decision']!='INFERRED']
    with st.expander('Unresolved or ambiguous development candidates — diagnostics, not graph edges'):
        table([{k:r.get(k,'') for k in ['mention','evidence_span','decision','reason','relation','source_url']} for r in diagnostics])
    st.caption(BOUNDARY)

elif chapter==5:
    heading(5,'What company roles can the verified websites actually support?')
    st.write(Q4)
    rows=data.result_table('Q4')
    search=st.text_input('Search Q4 by INN or legal name',key='q4_search')
    selected_role=st.selectbox('Role filter',['All','GENERAL_SUPPLIER','MANUFACTURER','DISTRIBUTOR','UNRESOLVED'],key='q4_role')
    shown=[r for r in rows if (not search or search.casefold() in (r['inn']+' '+r['legal_or_business_name']).casefold())
           and (selected_role=='All' or selected_role in (r['role_labels'] or 'UNRESOLVED').split('|'))]
    table(shown)
    labels=['GENERAL_SUPPLIER','MANUFACTURER','DISTRIBUTOR','UNRESOLVED']
    distribution=[{'Role':label,'Suppliers':sum(label in (r['role_labels'] or 'UNRESOLVED').split('|') for r in rows)} for label in labels]
    st.bar_chart(pd.DataFrame(distribution),x='Role',y='Suppliers',color='#167d8d')
    st.caption('No manufacturer or distributor role is evidenced by the saved accepted claims. Absence of evidence is not proof that such suppliers do not exist.')
    download(shown,'q4_results.csv','download_q4')
    inn=pick_supplier('q4_supplier',prefer_verified=True)
    st.write('**Identity verification:** '+(data.supplier(inn)['verification_method'] or 'UNRESOLVED'))
    evidence_panel(inn,'q4_evidence',kind='role')
    st.caption('The ten saved outcomes are preserved. Exported catalogue rows omit aggregated raw spans; exact examples here are restricted to development until human gold is frozen. Human source review remains separate.')

elif chapter==6:
    heading(6,'Historical procurement evidence AND a supported website role or product relation. An exact category mapping is not required.')
    st.write(Q5)
    st.code('Supplier → ProcurementLot → ProcurementItem → OKPD2Category\nSupplier → Role / ProductConcept; TextPassage → SUPPORTS → EvidenceClaim\nSupplier edge fact_id → EvidenceClaim (stored provenance reference)',language=None,wrap_lines=True)
    rows=visible_relation_rows()
    scope=st.radio('Result scope',['All ten suppliers','Qualifying suppliers'],horizontal=True,key='q5_scope')
    relation=st.selectbox('Displayed evidence relation',['All','Sales','Supply','Service','Refill','Mention / compatibility'],key='q5_relation')
    search=st.text_input('Search Q5 by INN or legal name',key='q5_search')
    flags={'Sales':'displayed_sales','Supply':'displayed_supply','Service':'displayed_service','Refill':'displayed_refill','Mention / compatibility':'displayed_mention'}
    shown=[r for r in rows if (scope=='All ten suppliers' or r['outcome']!='UNRESOLVED_WEB_EVIDENCE')
        and (relation=='All' or r[flags[relation]])
        and (not search or search.casefold() in (r['inn']+' '+r['legal_or_business_name']).casefold())]
    st.metric('Qualifying suppliers',sum(r['outcome']!='UNRESOLVED_WEB_EVIDENCE' for r in rows))
    table(shown);download(shown,'q5_results.csv','download_q5')
    st.caption('Saved Q5 outcomes use the complete frozen graph. Columns prefixed displayed_ distinguish relations in the currently visible development evidence; they do not relabel service or refill as supply.')
    st.write('Company-role evidence can satisfy Q5. Service is not product supply; cartridge refilling is not manufacturing; a printer compatibility statement is not printer sales evidence.')
    accepted=[r for r in data.links if r['decision']=='INFERRED']
    for link in accepted:
        st.info(f"The inferred code {link['code']} belongs to “{link['evidence_span']}” with relation {link['relation']}. It must not be generalized into a supplier’s sale of that product.")
    inn=pick_supplier('q5_supplier',prefer_verified=True)
    evidence_panel(inn,'q5_evidence')
    with st.expander('Inspect the historical source side'):
        supplier=next(r for r in data.top10 if r['inn']==inn)
        st.json(supplier)
    st.caption(BOUNDARY)

else:
    heading(7,'What the added web layer demonstrates — and what the evidence still cannot establish.')
    graph_tab,eval_tab,conclusion_tab=st.tabs(['Before and after','Scientific evaluation','Conclusions and reproducibility'])
    with graph_tab:
        comparison=[{'Layer':'Task 1','Nodes':stats['task1_nodes'],'Relationships':stats['task1_relationships']},
                    {'Layer':'Added Task 2','Nodes':stats['added_nodes'],'Relationships':stats['added_relationships']},
                    {'Layer':'Enriched total','Nodes':stats['enriched_nodes'],'Relationships':stats['enriched_relationships']}]
        table(comparison)
        a,b=st.columns(2)
        with a:st.bar_chart(pd.DataFrame([{'Type':k,'Added nodes':v} for k,v in stats['nodes_by_type'].items()]),x='Type',y='Added nodes',color='#a05f3e')
        with b:st.bar_chart(pd.DataFrame([{'Type':k,'Added relationships':v} for k,v in stats['relationships_by_type'].items()]),x='Type',y='Added relationships',color='#167d8d')
        st.write(f"The web layer adds {stats['accepted_role_claims']} role claims and {stats['accepted_product_claims']} product claims. {stats['unresolved_or_ambiguous_records']} diagnostic records remain unresolved or ambiguous. No new Supplier nodes were created.")
        summary=[{'Question':q.upper(),'Saved result rows':r['rows'],'Historical result integrity':r['matches_frozen_file']} for q,r in data.regression['q1_q3'].items()]
        summary += [{'Question':'Q4','Saved result rows':len(data.q4),'Historical result integrity':None},
                    {'Question':'Q5 qualifying','Saved result rows':sum(r['outcome']!='UNRESOLVED_WEB_EVIDENCE' for r in data.q5),'Historical result integrity':None}]
        table(summary)
        with st.expander('Q1–Q3 byte-equivalence and integrity report'):st.json(data.regression['q1_q3']);st.json(data.validation)
    with eval_tab:
        evaluation_panel()
        st.subheader('Development experiment — separate from accuracy evaluation')
        table(comparison_rows())
    with conclusion_tab:
        st.subheader('Hypothesis assessment')
        st.write('**H1:** Technical traceability is demonstrated with reproducible graph paths and provenance. Improvement in human comprehension has not been measured.')
        st.write('**H2:** Comparative accuracy remains pending human-reference evaluation.' if status['metrics'] is None else '**H2:** Assess the actual task-specific method comparisons above; equal or worse results must be reported honestly.')
        st.write('**H3:** Q4 and Q5 add website role and product-relation evidence that structured procurement tables alone do not contain. Coverage is limited, and human source review is still required.')
        st.subheader('Limits of the result')
        st.write(f"Verified websites cover {len(verified)}/{len(data.top10)} suppliers; the others remain unresolved. Both corpus splits contain the same two companies. Taxonomy inclusion/exclusion notes are incomplete, and semantic ambiguity remains.")
        st.caption(BOUNDARY)
        neo4j=data.regression.get('neo4j_executed',False)
        parity=data.root/'neo4j/parity_report.json'
        if parity.exists():
            from coursework.supplier_radar_kg.task2.demo.data_loader import read_json
            record=read_json(parity)
            neo4j=record.get('neo4j_executed') is True and record.get('parity_passed') is True
        st.write('**Query execution:** '+('Recorded Neo4j/Python parity is available.' if neo4j else 'The saved answers were executed by Python. Saved Cypher files were not executed; no running Neo4j server is required.'))
        st.write('The engineering result is one traceable graph combining frozen historical records with verified website statements. It is not a supplier-quality ranking or a completed scientific accuracy study.')
        with st.expander('Model revision, source hashes and launch instructions'):
            st.json({'model':data.model,'top10_source':data.manifest['top10_sha256'],'task1_graph':data.manifest['task1_graph_content_sha256']})
            st.code('cd /Users/marwan/Projects/RLT.Hack-RoboxTeam\ncoursework/supplier_radar_kg/task2/.venv/bin/python -m streamlit run coursework/supplier_radar_kg/task2/demo/app.py --server.address 127.0.0.1 --server.port 8503',language='bash')
        st.download_button('Download the supervisor demonstration guide',(DEMO/'DEMONSTRATION_GUIDE.md').read_bytes(),file_name='DEMONSTRATION_GUIDE.md',key='guide')

st.markdown('<div class="footnote">Supplier Radar / Task 2 · Saved research artifacts · Source evidence and uncertainty preserved</div>',unsafe_allow_html=True)
