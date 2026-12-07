"""Small hand-authored smoke set, not a benchmark or production accuracy claim."""
import argparse
import json
import time
from pathlib import Path

from app.services.nli import NLIService
from app.config import settings

parser = argparse.ArgumentParser()
parser.add_argument("--cases", default="tests/nli_smoke_cases.json")
parser.add_argument("--output", default="../test-results/nli-smoke.json")
args = parser.parse_args()
cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))
model = NLIService()
model.warmup()
rows = []
for case in cases:
    start = time.perf_counter()
    result = model.predict(case["premise"], case["hypothesis"])
    rows.append({**case, "predicted": result["label"], "confidence": result["confidence"], "seconds": time.perf_counter()-start})
f1s = []
for label in ("supported", "refuted", "neutral"):
    tp = sum(r["label"] == label and r["predicted"] == label for r in rows)
    fp = sum(r["label"] != label and r["predicted"] == label for r in rows)
    fn = sum(r["label"] == label and r["predicted"] != label for r in rows)
    f1s.append(2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0)
report = {"scope": "수작업 예시 9개에 대한 동작 점검. 일반 정확도를 대표하지 않음.", "model": settings.nli_model, "mode": settings.nli_mode, "count": len(rows), "macro_f1": sum(f1s)/3, "mean_seconds": sum(r["seconds"] for r in rows)/len(rows), "cases": rows}
out = Path(args.output)
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps({k:v for k,v in report.items() if k != "cases"}, ensure_ascii=False))
