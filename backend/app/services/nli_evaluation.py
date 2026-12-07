"""Pure, offline evaluation helpers. Gold labels are never passed to a model."""
from collections import Counter
import hashlib

LABELS = ("supported", "refuted", "neutral")
CATEGORIES = ("event", "number", "negation", "classification")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def validate_splits(dev: list[dict], holdout: list[dict]) -> None:
    ids, pairs = set(), set()
    for rows in (dev, holdout):
        for row in rows:
            if (not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k].strip()
                    for k in ("id", "family", "category", "premise", "hypothesis", "label"))
                    or row["label"] not in LABELS or row["category"] not in CATEGORIES):
                raise ValueError("Invalid evaluation row")
            if row["id"] in ids or (row["premise"], row["hypothesis"]) in pairs:
                raise ValueError("Duplicate ID or text pair across splits")
            ids.add(row["id"])
            pairs.add((row["premise"], row["hypothesis"]))
        counts = Counter((r["category"], r["label"]) for r in rows)
        if len(counts) != 12 or len(set(counts.values())) != 1:
            raise ValueError("Each split must balance all four categories and three labels")
    if {r["family"] for r in dev} & {r["family"] for r in holdout}:
        raise ValueError("Families must not overlap between development and holdout")


def rate(n: int, d: int) -> float | None:
    return n / d if d else None


def metrics(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0, "accuracy": None, "macro_f1": None}
    matrix = {gold: {pred: 0 for pred in LABELS} for gold in LABELS}
    for row in rows:
        matrix[row["label"]][row["prediction"]["label"]] += 1
    per_class = {}
    for label in LABELS:
        tp = matrix[label][label]
        fp = sum(matrix[g][label] for g in LABELS if g != label)
        fn = sum(matrix[label][p] for p in LABELS if p != label)
        per_class[label] = {"precision": rate(tp, tp + fp), "recall": rate(tp, tp + fn),
            "f1": rate(2 * tp, 2 * tp + fp + fn) or 0.}
    negatives = [r for r in rows if r["label"] != "supported"]
    false_support = sum(r["prediction"]["label"] == "supported" for r in negatives)
    confident_false = sum(r["prediction"]["label"] == "supported" and r["prediction"]["confidence"] >= .8 for r in negatives)
    policy_false = sum(r["policy_label"] == "supported" for r in negatives)
    decided = [r for r in rows if r["policy_label"] != "abstain"]
    return {"n": len(rows), "accuracy": sum(r["label"] == r["prediction"]["label"] for r in rows) / len(rows),
        "macro_f1": sum(v["f1"] for v in per_class.values()) / 3,
        "confusion_matrix": matrix, "per_class": per_class,
        "non_support_n": len(negatives), "false_support_n": false_support,
        "false_support_rate": rate(false_support, len(negatives)),
        "confident_false_support_n": confident_false,
        "confident_false_support_rate": rate(confident_false, len(negatives)),
        "guarded_false_support_n": policy_false, "guarded_false_support_rate": rate(policy_false, len(negatives)),
        "policy_decided_n": len(decided), "policy_coverage": len(decided) / len(rows),
        "policy_abstention_rate": 1 - len(decided) / len(rows),
        "policy_accuracy_on_decided": rate(sum(r["policy_label"] == r["label"] for r in decided), len(decided)),
        "mean_ms": sum(r["milliseconds"] for r in rows) / len(rows),
        "by_category": {cat: category_metrics([r for r in rows if r["category"] == cat]) for cat in CATEGORIES}}


def category_metrics(rows: list[dict]) -> dict:
    negatives = [r for r in rows if r["label"] != "supported"]
    return {"n": len(rows), "errors": sum(r["prediction"]["label"] != r["label"] for r in rows),
        "error_rate": rate(sum(r["prediction"]["label"] != r["label"] for r in rows), len(rows)),
        "non_support_n": len(negatives),
        "false_support_n": sum(r["prediction"]["label"] == "supported" for r in negatives),
        "false_support_rate": rate(sum(r["prediction"]["label"] == "supported" for r in negatives), len(negatives))}
