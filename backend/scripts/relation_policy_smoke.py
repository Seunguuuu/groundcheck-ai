"""Actual CPU inference on known diagnostic cases, NOT a new blind benchmark."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.compare_nli_models import encode_pair, save_new
from app.services.nli import normalize_probabilities
from app.services.relation_audit import audit_relations, apply_relation_policy
from app.services.verification_policy import comparison_guard


def run(args):
    cases=json.loads(Path(args.dataset).read_text(encoding="utf-8"))
    ids={"h-e01","h-e06","h-e07","h-e08","h-n04","h-n10","h-g07","h-g08"}
    cases=[r for r in cases if r["id"] in ids]
    if len(cases)!=8: raise ValueError("Eight known regression cases required")
    output=Path(args.output)
    if output.exists(): raise ValueError("Refusing to overwrite")
    output.mkdir(parents=True)
    revision="8adb042d524ecd5c26d3e3ba0e3fbcf7e2d0864c"
    save_new(output/"plan.json",{"cases":cases,"revision":revision,"scope":"Known diagnostics, provisional gold. Not independent generalization or hallucination reduction rate.",
        "relation_code_sha256":hashlib.sha256((Path(__file__).resolve().parents[1]/"app/services/relation_audit.py").read_bytes()).hexdigest()})
    import torch
    from transformers import AutoTokenizer,AutoModelForSequenceClassification
    torch.manual_seed(7);torch.set_num_threads(4)
    name="MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"
    tokenizer=AutoTokenizer.from_pretrained(name,revision=revision,trust_remote_code=False)
    model=AutoModelForSequenceClassification.from_pretrained(name,revision=revision,trust_remote_code=False).to("cpu").eval()
    rows=[]
    for case in cases:
        started=time.perf_counter()
        with torch.inference_mode():
            probs=normalize_probabilities(model.config.id2label,torch.softmax(model(**encode_pair(tokenizer,model,case["premise"],case["hypothesis"])).logits[0],dim=-1).tolist())
        label=max(probs,key=probs.get)
        raw={"label":label,"confidence":probs[label],"probabilities":probs}
        audit=audit_relations(case["hypothesis"],case["premise"])
        effective,held=apply_relation_policy(raw,audit)
        guard=comparison_guard(case["hypothesis"],case["premise"])
        before=raw["label"] if raw["confidence"]>=.8 and raw["label"]!="neutral" and not guard else "abstain"
        after=effective["label"] if effective["confidence"]>=.8 and effective["label"]!="neutral" and not guard else "abstain"
        rows.append({**case,"raw":raw,"before":before,"after":after,"held":held,"audit":audit,"milliseconds":(time.perf_counter()-started)*1000})
    result={"n":len(rows),"model":name,"revision":revision,"cases":rows,
        "raw_correct":sum(r["label"]==r["raw"]["label"] for r in rows),
        "before_decided":sum(r["before"]!="abstain" for r in rows),"after_decided":sum(r["after"]!="abstain" for r in rows),
        "before_wrong_support":sum(r["label"]!="supported" and r["before"]=="supported" for r in rows),
        "after_wrong_support":sum(r["label"]!="supported" and r["after"]=="supported" for r in rows),
        "note":"Known regression examples. Abstention is not factual correction. No LLM/search API used."}
    save_new(output/"results.json",result)
    print(json.dumps({k:v for k,v in result.items() if k!="cases"},ensure_ascii=False),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset",required=True);p.add_argument("--output",required=True)
    run(p.parse_args())
