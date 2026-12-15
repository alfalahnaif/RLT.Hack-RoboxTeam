#!/usr/bin/env python3
"""Link development product mentions to frozen 26.20 codes and freeze the method."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from entity_linking_lib import link_claim, load_taxonomy, taxonomy_hash
from extraction_lib import (
    CONFIG, admit, claims_for, dedupe, load_config, load_passages, sha256, split_ids, verified_inns, write_jsonl,
)

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(__file__).resolve().parent
EXTRACT = ROOT / "data" / "extraction"


def _versions() -> dict:
    import pymorphy3
    import rapidfuzz
    import sklearn
    return {"pymorphy3": pymorphy3.__version__, "rapidfuzz": rapidfuzz.__version__, "scikit-learn": sklearn.__version__}


def _dump(name, rows):
    write_jsonl(EXTRACT / name, rows)


def main() -> int:
    config = load_config()
    allowed = verified_inns()
    passages = admit(load_passages(), allowed, split_ids())
    development = [row for row in passages if row["split"] == "development"]
    evaluation = [row for row in passages if row["split"] == "evaluation"]
    taxonomy = load_taxonomy()
    improved = dedupe([claim for row in development for claim in claims_for(row, "improved")])
    products = [claim for claim in improved if claim["kind"] == "product" and claim["status"] == "ACCEPTED"]
    links = [link_claim(claim, config, taxonomy) for claim in products]
    roles = [claim for claim in improved if claim["kind"] == "role" and claim["status"] == "ACCEPTED"]
    rejected = [claim for claim in improved if claim["status"] == "REJECTED"]
    unresolved = [claim for claim in improved if claim["fact_state"] == "UNRESOLVED"] + [link for link in links if link["decision"] == "UNRESOLVED"]
    _dump("entity_links.jsonl", links)
    _dump("role_facts.jsonl", roles)
    _dump("product_facts.jsonl", products)
    _dump("unresolved_facts.jsonl", unresolved)
    _dump("rejected_claims.jsonl", rejected)
    freeze = {
        "gate": 6, "baseline": config["methods"]["baseline"], "improved": config["methods"]["improved"],
        "embedding_model": config["methods"]["embedding_model"], "embedding_executed": False,
        "embedding_blocker": "sentence_transformers is not installed; multilingual-e5-small was not executed",
        "linking": config["linking"], "taxonomy_codes": len(taxonomy), "taxonomy_sha256": taxonomy_hash(taxonomy),
        "development_passages": len(development), "evaluation_passages": len(evaluation),
        "development_sha256": sha256("".join(sorted(row["passage_id"] for row in development)).encode()),
        "evaluation_sha256": sha256("".join(sorted(row["passage_id"] for row in evaluation)).encode()),
        "config_sha256": sha256(CONFIG.read_bytes()),
        "extraction_code_sha256": sha256((BUILD / "extraction_lib.py").read_bytes()),
        "linking_code_sha256": sha256((BUILD / "entity_linking_lib.py").read_bytes()),
        "pymorphy3": True, "rapidfuzz": True, "held_out_used_for_tuning": False,
        "dependency_versions": _versions(),
    }
    freeze_path = ROOT / "evaluation" / "method_freeze_manifest.json"
    freeze_path.write_text(json.dumps(freeze, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # Locked predictions use the frozen configuration and are not an input to it.
    holdout = dedupe([claim for row in evaluation for claim in claims_for(row, "improved")])
    holdout_links = [link_claim(claim, config, taxonomy) for claim in holdout if claim["kind"] == "product" and claim["status"] == "ACCEPTED"]
    _dump("holdout_predictions.jsonl", holdout)
    _dump("holdout_entity_links.jsonl", holdout_links)
    manifest = {**freeze, "development_claims": len(improved), "development_roles": len(roles),
                "development_products": len({claim["label"] for claim in products}),
                "development_links": len(links), "inferred_links": sum(link["decision"] == "INFERRED" for link in links),
                "ambiguous_links": sum(link["decision"] == "AMBIGUOUS" for link in links),
                "unresolved_links": sum(link["decision"] == "UNRESOLVED" for link in links),
                "rejected_claims": len(rejected), "holdout_claims": len(holdout),
                "synthetic_results": False}
    (EXTRACT / "extraction_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: manifest[key] for key in ("development_claims", "development_roles", "inferred_links", "unresolved_links", "rejected_claims", "holdout_claims")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
