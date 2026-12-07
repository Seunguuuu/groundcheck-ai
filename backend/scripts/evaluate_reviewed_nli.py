"""Evaluate a declared two-reviewer locked dataset. No LLM/search calls.

SHA is integrity bookkeeping, not proof of reviewer identity or secrecy.
"""
import argparse
import gc
import hashlib
import json
from pathlib import Path
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.compare_nli_models import encode_pair, save_new
from app.services.nli import normalize_probabilities
from app.services.nli_evaluation import metrics
from app.services.relation_audit import audit_relations, apply_relation_policy
from app.services.verification_policy import comparison_guard


def validate_locked(data):
    rows = data.get("cases",[])
    if data.get("locked") is not True or not isinstance(rows,list) or not 1 <= len(rows) <= 1000:
        raise ValueError("A locked nonempty human-reviewed file is required")
    encoded = json.dumps(rows,ensure_ascii=False,separators=(",",":")).encode()
    if hashlib.sha256(encoded).hexdigest() != data.get("dataset_sha256"):
        raise ValueError("Dataset SHA-256 mismatch")
    ids, pairs = set(), set()
    for row in rows:
        if any(not isinstance(row.get(k),str) or not row[k].strip() for k in
               ("id","family","category","premise","hypothesis","reviewer_a","reviewer_b")):
            raise ValueError("Incomplete case")
        if row["reviewer_a"].strip().casefold() == row["reviewer_b"].strip().casefold():
            raise ValueError("Distinct declared reviewers required")
        if row.get("label_a") not in {"supported","refuted","neutral"} or not row.get("label_a") == row.get("label_b") == row.get("label"):
            raise ValueError("Two-reviewer label agreement required")
        if row["category"] not in {"event","number","negation","classification"}:
            raise ValueError("Unknown category")
        pair = (row["premise"],row["hypothesis"])
        if row["id"] in ids or pair in pairs:
            raise ValueError("Duplicate ID or pair")
        ids.add(row["id"]); pairs.add(pair)
    return rows


def run(args):
    data = json.loads(Path(args.input).read_text(encoding="utf-8"))
    cases = validate_locked(data)  # Validate before downloading/calling any model.
    models = json.loads(Path(args.models).read_text(encoding="utf-8"))
    output = Path(args.output)
    if output.exists():
        raise ValueError("Refusing to overwrite prior results")
    output.mkdir(parents=True)
    save_new(output/"frozen-input.json",data)
    import torch
    import transformers
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    torch.manual_seed(7); torch.set_num_threads(4)
    summary = {"dataset_sha256":data["dataset_sha256"],"models":models,
        "torch":torch.__version__,"transformers":transformers.__version__,"device":"cpu",
        "code_sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),
            Path(__file__).resolve().parents[1]/"app/services/relation_audit.py",
            Path(__file__).resolve().parents[1]/"app/services/verification_policy.py"]},"results":[],
        "note":"Declared two-reviewer labels; independent identities not authenticated. No model selection or production changes."}
    save_new(output/"plan-before-inference.json",summary)
    for spec in models:
        print("Loading",spec["role"],flush=True)
        tokenizer = AutoTokenizer.from_pretrained(spec["id"],revision=spec["revision"],trust_remote_code=False)
        model = AutoModelForSequenceClassification.from_pretrained(spec["id"],revision=spec["revision"],trust_remote_code=False).to("cpu").eval()
        with torch.inference_mode():
            model(**encode_pair(tokenizer,model,cases[0]["premise"],cases[0]["hypothesis"]))
        rows=[]; browser_cases=[]
        for case in cases:
            started=time.perf_counter()
            with torch.inference_mode():
                values=torch.softmax(model(**encode_pair(tokenizer,model,case["premise"],case["hypothesis"])).logits[0],dim=-1).tolist()
            ms=(time.perf_counter()-started)*1000
            probs=normalize_probabilities(model.config.id2label,values)
            label=max(probs,key=probs.get)
            raw={"label":label,"confidence":probs[label],"probabilities":probs}
            audit=audit_relations(case["hypothesis"],case["premise"])
            effective,held=apply_relation_policy(raw,audit)
            guard=comparison_guard(case["hypothesis"],case["premise"])
            policy=effective["label"] if not guard and not held and effective["confidence"]>=.8 and effective["label"]!="neutral" else "abstain"
            rows.append({**case,"prediction":raw,"policy_label":policy,"relation_audit":audit,
                "relation_held":held,"guard_reason":guard,"milliseconds":ms})
            browser_cases.append({**case,"prediction":label})
        result={"model":spec,"metrics":metrics(rows),"cases":rows}
        save_new(output/(spec["role"]+".json"),result)
        save_new(output/(spec["role"]+"-review-ui.json"),{"version":data.get("version","reviewed")+"-scored",
            "locked":True,"cases":browser_cases,"dataset_sha256":hashlib.sha256(json.dumps(browser_cases,ensure_ascii=False,separators=(",",":")).encode()).hexdigest(),
            "prediction_model":spec,"input_dataset_sha256":data["dataset_sha256"]})
        summary["results"].append({"model":spec,"metrics":result["metrics"]})
        del model,tokenizer
        gc.collect()
    save_new(output/"summary.json",summary)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",required=True)
    parser.add_argument("--models",default=str(Path(__file__).resolve().parents[2]/"examples/nli-evaluation/models-v1.json"))
    parser.add_argument("--output",required=True)
    run(parser.parse_args())
