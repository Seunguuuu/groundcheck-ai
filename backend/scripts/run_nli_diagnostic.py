"""Real local NLI only; no search/LLM API. Small constructed diagnostics, not an accuracy benchmark."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import settings
from app.services.nli import NLIService
from app.services.verification_policy import comparison_guard


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    target = Path(args.output)
    if target.exists():
        raise ValueError("Refusing to overwrite existing results")
    cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
    if settings.nli_mode != "transformers" or len(cases) > 30:
        raise ValueError("Real NLI mode required and max 30 diagnostic pairs")
    service = NLIService()
    rows = []
    for case in cases:
        comparison = service.compare_sources(case["premise"], case["hypothesis"])
        match = (comparison["conflict"] == case["expected_conflict"] if "expected_conflict" in case
                 else comparison["forward"]["label"] == case["expected"])
        rows.append({**case, **comparison, "diagnostic_match": match,
            "comparison_guard": comparison_guard(case["hypothesis"], case["premise"])})
        print(case["id"], "match" if match else "mismatch", flush=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({"model": settings.nli_model,
        "note": "Constructed diagnostic cases; not independent human evaluation or general accuracy.",
        "matches": sum(r["diagnostic_match"] for r in rows), "count": len(rows), "cases": rows},
        ensure_ascii=False, indent=2), encoding="utf-8")
