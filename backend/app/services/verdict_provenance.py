"""Separate automatic NLI+policy output from later human decisions.

Legacy effective labels remain available for compatibility. They must never be
used to reconstruct an automatic prediction after a human has changed them.
Projection is read-only; historical rows/snapshots are never rewritten here.
"""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import math


LABELS = {"supported", "refuted", "neutral"}
METHODS = {"nli", "insufficient_evidence", "conflicting_evidence"}


def _dict(value):
    if isinstance(value, dict):
        return value
    dump = getattr(value, "model_dump", None)
    return dump() if callable(dump) else {}


def _list(value):
    return value if isinstance(value, (list, tuple)) else []


def _reviewed(verdict):
    item = _dict(verdict)
    # Any explicit human decision means this is not an automatic completion,
    # including malformed legacy metadata that cannot be displayed as a label.
    return bool(item.get("human_reviewed") or item.get("human_decision") is not None)


def has_human_review(verdicts):
    return any(_reviewed(verdict) for verdict in _list(verdicts))


def completion_kind(status, verdicts, coverage=None):
    """One shared completion policy for API fields and delivery metadata."""
    if status == "abstained":
        return "unverifiable_closed"
    if status != "completed":
        return "pending_review" if status == "needs_review" else "no_verifiable_answer"
    if has_human_review(verdicts):
        return "human_reviewed"
    if not verdicts:
        return "no_verifiable_answer"
    if _dict(_dict(coverage).get("web_corroboration")).get("requires_human_review"):
        return "pending_review"
    return "automatic_verified"


def _automatic_snapshot(value):
    """Copy the effective automatic policy result, not a raw source NLI pair."""
    item = _dict(value)
    confidence = item.get("confidence")
    probabilities = item.get("probabilities")
    if (item.get("label") not in LABELS or isinstance(confidence, bool)
            or not isinstance(confidence, (int, float)) or not math.isfinite(confidence)
            or not 0 <= confidence <= 1 or not isinstance(probabilities, dict)
            or not probabilities):
        return None
    if any(label not in LABELS or isinstance(value, bool)
           or not isinstance(value, (int, float)) or not math.isfinite(value)
           or not 0 <= value <= 1 for label, value in probabilities.items()):
        return None
    method = item.get("verification_method", "nli")
    explanation = item.get("explanation", "")
    if method not in METHODS or not isinstance(explanation, str):
        return None
    return {"label": item["label"], "confidence": confidence,
            "probabilities": deepcopy(probabilities), "explanation": explanation,
            "verification_method": method}


def _human_snapshot(value):
    item = _dict(value)
    if item.get("label") not in LABELS:
        return None
    comment = item.get("comment", "")
    return {"label": item["label"], "comment": comment if isinstance(comment, str) else ""}


def _matching_reviews(state, verdict):
    claim_id = verdict.get("id")
    run_id = state.get("thread_id") or state.get("id")
    if not claim_id:
        return []
    rows = []
    for row in _list(state.get("reviews")):
        row = _dict(row)
        if str(row.get("claim_id")) != str(claim_id):
            continue
        if row.get("run_id") is not None and (run_id is None or str(row["run_id"]) != str(run_id)):
            continue
        decision = _human_snapshot({"label": row.get("human_label", row.get("label")), "comment": row.get("comment", "")})
        rows.append((row, decision))
    return rows


def _review_order(row):
    created = row.get("created_at")
    try:
        when = created if isinstance(created, datetime) else datetime.fromisoformat(str(created).replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        timestamp = when.timestamp()
    except (ValueError, TypeError, OverflowError, OSError):
        timestamp = float("-inf")
    # SQL human_reviews.id is BIGSERIAL: numeric 10 is newer than 9 even
    # when both rows share a transaction timestamp or IDs arrive as strings.
    try:
        numeric_id = int(row.get("id"))
    except (ValueError, TypeError, OverflowError):
        numeric_id = -1
    return timestamp, numeric_id, str(row.get("id", ""))


def _matching_history(state, verdict):
    """Require the same answer version, claim ID AND complete claim text."""
    answer = state.get("answer")
    if (not isinstance(answer, str) or not verdict.get("id")
            or not isinstance(verdict.get("claim"), str) or not verdict["claim"]):
        return []
    version = hashlib.sha256(answer.encode("utf-8")).hexdigest()
    matching = []
    for step in _list(state.get("revision_history")):
        if not isinstance(step, dict) or step.get("answer") != answer:
            continue
        if step.get("answer_version") not in (None, version):
            continue
        for candidate in _list(step.get("verdicts")):
            candidate = _dict(candidate)
            if (str(candidate.get("id")) == str(verdict.get("id"))
                    and candidate.get("claim") == verdict.get("claim")):
                matching.append((step, candidate))
    return matching


def _explicit_human_step(step, claim_id):
    return (step.get("phase") == "human_review"
            or _dict(step.get("decision")).get("action") == "human_review_completed"
            or str(claim_id) in {str(value) for value in _list(step.get("reviewed_claim_ids"))}
            or any(str(d.get("claim_id")) == str(claim_id)
                   for d in _list(step.get("review_decisions")) if isinstance(d, dict)))


def _human_step(step, claim_id):
    malformed = (step.get("decision") is not None and not isinstance(step["decision"], dict)) or any(
        step.get(key) is not None and not isinstance(step[key], (list, tuple))
        for key in ("reviewed_claim_ids", "review_decisions"))
    return malformed or _explicit_human_step(step, claim_id)


def _recover_automatic(state, verdict):
    explicit = _automatic_snapshot(verdict.get("automatic_verdict"))
    if explicit is not None:
        return explicit
    if not _reviewed(verdict):
        return _automatic_snapshot(verdict)
    candidates = []
    for step, candidate in _matching_history(state, verdict):
        original = _automatic_snapshot(candidate.get("automatic_verdict"))
        if original is None and not _reviewed(candidate) and not _human_step(step, verdict.get("id")):
            original = _automatic_snapshot(candidate)
        if original is not None and original not in candidates:
            candidates.append(original)
    # Conflicting historical snapshots cannot identify one immutable original.
    return candidates[0] if len(candidates) == 1 else None


def _recover_human(state, verdict):
    reviews = _matching_reviews(state, verdict)
    if reviews:
        return deepcopy(max(reviews, key=lambda pair: _review_order(pair[0]))[1])
    explicit = _human_snapshot(verdict.get("human_decision"))
    if explicit is not None:
        return explicit
    if not _reviewed(verdict):
        return None
    for step, candidate in reversed(_matching_history(state, verdict)):
        if not _human_step(step, verdict.get("id")) and not _reviewed(candidate):
            continue
        human = _human_snapshot(candidate.get("human_decision"))
        if human is not None and human["label"] == verdict.get("label"):
            return human
        for decision in reversed(_list(step.get("review_decisions"))):
            if isinstance(decision, dict) and str(decision.get("claim_id")) == str(verdict.get("id")):
                human = _human_snapshot(decision)
                if human is not None and human["label"] == verdict.get("label"):
                    return human
    # The legacy effective label is a valid human decision when explicitly
    # marked human_reviewed, but its old confidence is NOT human confidence.
    return _human_snapshot({"label": verdict.get("label"), "comment": ""})


def annotate_verdicts(state):
    """Return an enriched copy; never mutate saved results or historical logs."""
    result = deepcopy(state)
    projected = []
    for value in _list(state.get("verdicts")):
        verdict = deepcopy(_dict(value))
        from_database = bool(_matching_reviews(state, verdict))
        from_history = any(_explicit_human_step(step, verdict.get('id')) or _reviewed(candidate)
                           for step, candidate in _matching_history(state, verdict))
        if from_database or from_history:
            # A stale legacy boolean must not make a human-adjusted SQL row
            # look like an untouched automatic output.
            verdict["human_reviewed"] = True
        original = _recover_automatic(state, verdict)
        human = _recover_human(state, verdict)
        verdict["automatic_verdict"] = original
        verdict["human_decision"] = human
        # Keep an explicit review marker even if malformed human metadata could
        # not be interpreted, so failed recovery cannot turn it into automation.
        verdict["human_reviewed"] = from_database or from_history or _reviewed(_dict(value))
        if from_database and human is not None:
            verdict["label"] = human["label"]
        projected.append(verdict)
    result["verdicts"] = projected
    return result


def apply_human_decisions(state, decisions):
    """Capture automatic provenance BEFORE changing the compatibility label."""
    verdicts = annotate_verdicts(state)["verdicts"]
    by_id = {str(item["claim_id"]): item for item in decisions}
    for verdict in verdicts:
        decision = by_id.get(str(verdict.get("id")))
        if decision is None:
            continue
        human = _human_snapshot(decision)
        if human is None:
            raise ValueError("지원하지 않는 검수 판정입니다.")
        verdict["human_decision"] = human
        verdict["label"] = human["label"]
        verdict["human_reviewed"] = True
    return verdicts
