"""Frozen local CPU NLI comparison. Never modifies production config or calls LLM/search.

Self-authored diagnostics are not independently human-annotated private benchmarks.
Freeze BEFORE running. Development selection is locked before holdout predictions.
"""
import argparse
from datetime import datetime, timezone
import gc
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.nli import normalize_probabilities
from app.services.nli_evaluation import digest, metrics, validate_splits
from app.services.verification_policy import comparison_guard

ROOT = Path(__file__).resolve().parents[2]
BACKEND = Path(__file__).resolve().parents[1]
FILES = {"dev": ROOT / "examples/nli-evaluation/dev-v1.json",
         "holdout": ROOT / "examples/nli-evaluation/holdout-v1.json",
         "models": ROOT / "examples/nli-evaluation/models-v1.json",
         "policy": BACKEND / "app/services/verification_policy.py",
         "nli": BACKEND / "app/services/nli.py",
         "references": BACKEND / "app/services/reference_sources.py",
         "metrics": BACKEND / "app/services/nli_evaluation.py",
         "runner": Path(__file__).resolve()}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save_new(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)


def hashes():
    return {name: digest(path.read_bytes()) for name, path in FILES.items()}


def encode_pair(tokenizer, model, premise, hypothesis):
    encoded = tokenizer(premise, hypothesis, return_tensors="pt", truncation=False)
    ids=encoded['input_ids']
    length=ids.shape[-1] if hasattr(ids,'shape') else len(ids)
    if length>512:
        raise ValueError('NLI 평가 입력이 512토큰을 초과합니다. 원문을 잘라 정확도를 계산하지 않습니다. 긴 원문은 별도 구간 진단으로 평가하세요.')
    # Some KLUE tokenizers emit BERT segment IDs for a RoBERTa head with only
    # one segment embedding. Omit that unsupported field; text is unchanged.
    if getattr(model.config, "type_vocab_size", None) == 1:
        encoded.pop("token_type_ids", None)
    return encoded


def predict_rows(model, tokenizer, cases, torch):
    rows = []
    for case in cases:
        # The only inputs to the classifier are these two original text fields.
        started = time.perf_counter()
        encoded = encode_pair(tokenizer, model, case["premise"], case["hypothesis"])
        with torch.inference_mode():
            probs = torch.softmax(model(**encoded).logits[0], dim=-1).tolist()
        milliseconds = (time.perf_counter() - started) * 1000
        normalized = normalize_probabilities(model.config.id2label, probs)
        label = max(normalized, key=normalized.get)
        prediction = {"label": label, "confidence": normalized[label], "probabilities": normalized}
        guard = comparison_guard(case["hypothesis"], case["premise"])
        policy_label = label if not guard and normalized[label] >= .8 and label != "neutral" else "abstain"
        rows.append({**case, "prediction": prediction, "guard_reason": guard,
            "policy_label": policy_label, "milliseconds": round(milliseconds, 3)})
    return rows


def run(args):
    dev, holdout, models = (read_json(FILES[k]) for k in ("dev", "holdout", "models"))
    validate_splits(dev, holdout)
    if args.freeze:
        save_new(Path(args.plan), {"created_at": datetime.now(timezone.utc).isoformat(),
            "hashes": hashes(), "models": models, "dev_n": len(dev), "holdout_n": len(holdout),
            "selection": "development raw false_support_n ascending, macro_f1 descending, mean_ms ascending",
            "threshold": .8, "device": "cpu", "threads": 4, "max_length": 512,
            "annotation": "agent-authored provisional labels; independent human review pending",
            "scope": "pairwise model + comparison guard/.8 selective policy; not full web/LLM pipeline",
            "holdout_policy": "No tuning, threshold changes or winner reselection after inspecting holdout"})
        print("Frozen evaluation plan created; no model calls.", flush=True)
        return
    plan = read_json(Path(args.plan))
    if plan["hashes"] != hashes():
        raise ValueError("Frozen inputs/code changed; do not reuse holdout silently")
    output = Path(args.output)
    if output.exists():
        raise ValueError("Refusing to overwrite existing run")
    output.mkdir(parents=True)
    import torch
    import transformers
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    torch.manual_seed(7)
    torch.set_num_threads(4)
    summary = {"plan": plan, "torch": torch.__version__, "transformers": transformers.__version__,
               "development": [], "holdout": [], "selected_on_dev": None}

    def evaluate(spec, split, cases):
        print("Loading", spec["id"], split, flush=True)
        started = time.perf_counter()
        tokenizer = AutoTokenizer.from_pretrained(spec["id"], revision=spec["revision"], trust_remote_code=False)
        model = AutoModelForSequenceClassification.from_pretrained(spec["id"], revision=spec["revision"], trust_remote_code=False)
        model.to("cpu").eval()
        load_seconds = time.perf_counter() - started
        # Warmup is excluded from per-pair timing. No gold labels are used.
        encoded = encode_pair(tokenizer, model, cases[0]["premise"], cases[0]["hypothesis"])
        with torch.inference_mode():
            model(**encoded)
        rows = predict_rows(model, tokenizer, cases, torch)
        result = {"model": spec, "split": split, "load_seconds": round(load_seconds, 3),
                  "metrics": metrics(rows), "cases": rows, "id2label": model.config.id2label}
        save_new(output / (split + "-" + spec["role"] + ".json"), result)
        del model, tokenizer, encoded
        gc.collect()
        print("Completed", spec["role"], split, result["metrics"]["n"], flush=True)
        return {"model": spec, "metrics": result["metrics"]}

    eligible = []
    for spec in models:
        try:
            summary["development"].append(evaluate(spec, "dev", dev))
            eligible.append(spec)
        except Exception as error:
            print("Model failed", spec["role"], type(error).__name__, flush=True)
            summary["development"].append({"model": spec, "error": type(error).__name__})
    ranked = sorted((r for r in summary["development"] if "metrics" in r),
        key=lambda r: (r["metrics"]["false_support_n"], -r["metrics"]["macro_f1"], r["metrics"]["mean_ms"]))
    summary["selected_on_dev"] = ranked[0]["model"]["id"] if ranked else None
    save_new(output / "selection-before-holdout.json", summary)
    for spec in eligible:
        try:
            summary["holdout"].append(evaluate(spec, "holdout", holdout))
        except Exception as error:
            summary["holdout"].append({"model": spec, "error": type(error).__name__})
    save_new(output / "summary.json", summary)
    print("Finished; production model unchanged; human review still required.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", default="/tmp/nli-comparison-run")
    run(parser.parse_args())
