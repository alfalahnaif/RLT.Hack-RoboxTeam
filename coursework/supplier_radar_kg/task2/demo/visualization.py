"""Bounded real graph neighborhoods; dotted arrows are property references, not new edges."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

COLORS = {'Supplier':'#167d8d','Customer':'#4c668c','ProcurementLot':'#182b49','ProcurementItem':'#716287',
          'OKPD2Category':'#8b6b39','SupplierRole':'#a05f3e','ProductConcept':'#a05f3e','TextPassage':'#657949',
          'EvidenceClaim':'#a05f3e','WebPage':'#657949'}


def quote(text):
    return json.dumps(str(text),ensure_ascii=False)


@dataclass
class Neighborhood:
    nodes: dict = field(default_factory=dict)
    edges: list = field(default_factory=list)

    def node(self, key, kind, props):
        self.nodes[key] = dict(props, node_id=key, node_type=kind)

    def edge(self, source, target, label, props, reference=False):
        if source not in self.nodes or target not in self.nodes:
            raise ValueError('Graph endpoint missing')
        self.edges.append(dict(props,source_id=source,target_id=target,label=label,reference=reference))


def neighborhood(data, inn, evidence=None, mode='Combined evidence', limit=3, frozen=False):
    view=Neighborhood()
    supplier=next(r for r in data.top10 if r['inn']==inn)
    sid=supplier['supplier_node_id']
    view.node(sid,'Supplier',dict(supplier,name=data.supplier(inn).get('legal_or_business_name','')))
    if evidence is not None and mode in {'Historical evidence','Combined evidence'}:
        lot=evidence['lot']; lid=lot['node_id']
        view.node(lid,'ProcurementLot',lot)
        for edge in evidence['participation']:
            view.edge(sid,lid,'PARTICIPATED_IN',edge)
        selected=evidence['items'][:2]
        for item in selected:
            iid=item['node_id']; view.node(iid,'ProcurementItem',item)
            contains=next(e for e in evidence['contains'] if e['target_id']==iid)
            classified=next(e for e in evidence['classified_as'] if e['source_id']==iid)
            cid=classified['target_id']; view.node(cid,'OKPD2Category',{'okpd2_code':item['okpd2_code']})
            view.edge(lid,iid,'CONTAINS',contains);view.edge(iid,cid,'CLASSIFIED_AS',classified)
        for edge in evidence['published']:
            view.node(edge['source_id'],'Customer',{'customer_inn':lot['customer_inn']})
            view.edge(edge['source_id'],lid,'PUBLISHED',edge)
    if mode=='Historical evidence':
        return view
    claims=data.visible_claims(inn,frozen)
    mapped_ids={e['fact_id'] for e in data.edges['MAPPED_TO'] if e['inn']==inn}
    if mode=='Product category linking':
        claims=[c for c in claims if c['fact_id'] in mapped_ids]
    else:
        # Show both actual evidence families in a small default neighborhood.
        first=[next((c for c in claims if c['kind']==kind),None) for kind in ['role','product']]
        first=[c for c in first if c is not None]
        chosen={c['fact_id'] for c in first}
        claims=first+[c for c in claims if c['fact_id'] not in chosen]
    for claim in claims[:limit]:
        fid, nid, pid=claim['fact_id'],claim['node_id'],claim['passage_id']
        kind='HAS_ROLE' if claim['kind']=='role' else 'HAS_PRODUCT_EVIDENCE'
        edge=next(e for e in data.edges[kind] if e['fact_id']==fid and e['source_id']==sid)
        target=edge['target_id'];target_kind=edge['target_type']
        props=next(n for n in data.nodes[target_kind] if n['node_id']==target)
        view.node(target,target_kind,props)
        view.edge(sid,target,kind+'\n'+(claim.get('relation') or claim['label']),edge)
        view.node(nid,'EvidenceClaim',claim)
        passage=data.passages[pid]
        view.node(pid,'TextPassage',dict(passage,node_id=pid))
        support=next(e for e in data.edges['SUPPORTS'] if e['fact_id']==fid)
        view.edge(pid,nid,'SUPPORTS',support)
        # The CSVs carry fact_id on the supplier edge, not a ProductConcept→Claim edge.
        view.edge(target,nid,'selected edge fact_id reference',{'fact_id':fid},reference=True)
        page_id=passage['page_id']
        view.node(page_id,'WebPage',data.pages[page_id])
        view.edge(pid,page_id,'page_id reference',{'page_id':page_id},reference=True)
        for mapping in data.edges['MAPPED_TO']:
            if mapping['fact_id']==fid and mapping['supplier_node_id']==sid:
                cid=mapping['target_id']
                view.node(cid,'OKPD2Category',{'okpd2_code':mapping['okpd2_code']})
                view.edge(target,cid,'MAPPED_TO\nINFERRED · '+mapping['relation'],mapping)
    return view


def graph_dot(view):
    lines=['digraph G {','graph [rankdir=LR,bgcolor="transparent",pad="0.2",ranksep="0.75"];',
           'node [shape=box,style="rounded,filled",fontname="Arial",fontsize=11,fontcolor="white",penwidth=0,margin="0.14"];',
           'edge [fontname="Arial",fontsize=9,color="#6a7c8b",fontcolor="#40566b",arrowsize=0.6];']
    for key,row in view.nodes.items():
        kind=row['node_type']
        property_name={'Supplier':'inn','Customer':'customer_inn','ProcurementLot':'lot_id',
            'ProcurementItem':'product_name_raw','OKPD2Category':'okpd2_code','SupplierRole':'role_label',
            'ProductConcept':'concept_label','EvidenceClaim':'evidence_span','TextPassage':'text','WebPage':'final_url'}[kind]
        text=row.get(property_name) or row.get('source_url') or key
        label=kind+'\n'+str(text)[:65]
        lines.append(f'{quote(key)} [label={quote(label)},fillcolor={quote(COLORS[kind])}];')
    for edge in view.edges:
        style='dotted' if edge.get('reference') else 'dashed' if edge.get('fact_state')=='INFERRED' else 'solid'
        lines.append(f'{quote(edge["source_id"])} -> {quote(edge["target_id"])} [label={quote(edge["label"])},style={quote(style)}];')
    return '\n'.join(lines+['}'])


def flow_dot(labels, selected=None):
    lines=['digraph G {graph [rankdir=LR,bgcolor="transparent"];node [shape=box,style="rounded,filled",fontname="Arial",fontsize=10,fontcolor="white",penwidth=0];edge [color="#8c9ca3"];']
    for index,label in enumerate(labels):
        color='#167d8d' if label==selected else '#182b49'
        lines.append(f'n{index} [label={quote(label)},fillcolor={quote(color)}];')
        if index:lines.append(f'n{index-1} -> n{index};')
    return '\n'.join(lines+['}'])
