"""Local model only: inspect saved source pairs in both directions, no LLM API."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.nli import NLIService


if __name__ == "__main__":
    report = json.loads(sys.stdin.read())
    result = report["cases"][0]["result"]
    evidence = result["answer_coverage"]["retrieval"][0]["conflicting_evidence"]
    nli = NLIService()
    pairs = [(evidence[0]["text"], e["text"]) for e in evidence[1:]]
    pairs += [(e["text"], "호주의 수도는 캔버라입니다.") for e in evidence]
    pairs += [("호주의 수도는 캔버라입니다.", "호주의 수도는 시드니입니다."),
              ("한글은 1443년에 창제되었습니다.", "한글은 1446년에 창제되었습니다.")]
    for left, right in pairs:
        print(json.dumps({"premise": left, "hypothesis": right,
            "forward": nli.predict(left, right), "reverse": nli.predict(right, left)}, ensure_ascii=False), flush=True)
