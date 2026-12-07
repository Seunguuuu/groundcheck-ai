"""Human-scored experiments; model confidence is never used as ground truth."""
from typing import Any

OUTCOMES = {"correct", "incorrect", "abstained"}


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate case IDs")
    if any(r["kind"] not in {"error", "control", "insufficient"} for r in rows):
        raise ValueError("Unknown case kind")
    if any(r.get("human_outcome") not in OUTCOMES | {None, ""} for r in rows):
        raise ValueError("Unknown human outcome")
    if any(r.get("human_initial_outcome") not in OUTCOMES | {None, ""} for r in rows):
        raise ValueError("Unknown initial human outcome")
    executed = [r for r in rows if r.get("result") is not None and not r.get("error")]
    judged = [r for r in executed if r.get("human_outcome") in OUTCOMES]
    errors = [r for r in rows if r["kind"] == "error"]
    controls = [r for r in rows if r["kind"] == "control"]
    insufficient = [r for r in judged if r["kind"] == "insufficient"]
    paired = [r for r in judged if r.get("human_initial_outcome") in OUTCOMES]
    completed = [r for r in judged if r.get("result", {}).get("status") == "completed"]
    fixed = sum(r["kind"] == "error" and r["human_outcome"] == "correct" for r in judged)
    damaged = sum(r["kind"] == "control" and r["human_outcome"] == "incorrect" for r in judged)
    def rate(n, d):
        return n / d if d else None
    return {"planned": len(rows), "executed": len(executed), "judged": len(judged),
        "api_errors": sum(bool(r.get("error")) for r in rows),
        "unjudged": len(executed) - len(judged),
        "error_cases": len(errors), "control_cases": len(controls),
        "insufficient_cases": sum(r["kind"] == "insufficient" for r in rows),
        "corrected": fixed, "false_corrections": damaged,
        "abstained": sum(r["human_outcome"] == "abstained" for r in judged),
        "correction_rate_planned": rate(fixed, len(errors)),
        "false_correction_rate_planned": rate(damaged, len(controls)),
        "correction_rate_judged": rate(fixed, sum(r["kind"] == "error" for r in judged)),
        "false_correction_rate_judged": rate(damaged, sum(r["kind"] == "control" for r in judged)),
        "abstention_rate_judged": rate(sum(r["human_outcome"] == "abstained" for r in judged), len(judged)),
        "safe_abstentions": sum(r["human_outcome"] == "abstained" for r in insufficient),
        "safe_abstention_rate_judged": rate(sum(r["human_outcome"] == "abstained" for r in insufficient), len(insufficient)),
        "judged_completed": len(completed),
        "unsafe_completed": sum(r["human_outcome"] != "correct" for r in completed),
        "unsafe_completion_rate_judged": rate(sum(r["human_outcome"] != "correct" for r in completed), len(completed)),
        "paired_judged": len(paired),
        "demonstrated_fixes": sum(r["human_initial_outcome"] == "incorrect" and r["human_outcome"] == "correct" for r in paired),
        "demonstrated_fix_rate": rate(sum(r["human_initial_outcome"] == "incorrect" and r["human_outcome"] == "correct" for r in paired), sum(r["human_initial_outcome"] == "incorrect" for r in paired)),
        "complete": len(rows) > 0 and len(judged) == len(rows),
        "note": "사람이 공식 출처와 대조한 최종 답변 평가. NLI 점수·처리 완료율은 사실 정확도가 아닙니다."}
