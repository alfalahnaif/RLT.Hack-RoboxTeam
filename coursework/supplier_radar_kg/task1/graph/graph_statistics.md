# Gate 2 graph statistics

Frozen Gate 1 commit: `3845787b59d79a45c622726b6b6c39e6c51904b7`.

Graph SHA-256: `34421f191566be599d1528769e434f3b583250cbed9265c23462a8862e9fe1e7`.

## Nodes

| Type | Count |
|---|---:|
| Supplier | 2887 |
| Customer | 2544 |
| ProcurementLot | 19938 |
| ProcurementItem | 53517 |
| OKPD2Category | 118 |

## Relationships

| Type | Count |
|---|---:|
| PUBLISHED | 19712 |
| CONTAINS | 53517 |
| CLASSIFIED_AS | 53517 |
| PARTICIPATED_IN | 51685 |

Total: 79004 nodes; 178431 relationships.

Unresolved customer lots: 226; these have no PUBLISHED edge.
Observed winner/non-winner relations: 17951/33734.
Flagged supplier nodes retained: 1.

Isolated nodes by type: {"Customer":0,"OKPD2Category":0,"ProcurementItem":0,"ProcurementLot":0,"Supplier":0}

A referenced group category may be an index-only node when no item is classified directly at group depth. No unrequested category hierarchy edges are added.

All canonical node IDs/properties and history IDs/provenance are retained. Supplier-to-item relationships and fulfilled-delivery claims are not inferred. Platform coverage limitations and invalid identifiers remain as documented in the frozen input.
