from dataclasses import replace
from types import SimpleNamespace
import json
from pathlib import Path

import pytest
import app.graph as graph_module
from app.graph import VerificationGraph
from app.schemas import Evidence, ExternalEvidence
from app.services.evaluation import summarize
from app.services.verification_policy import comparison_guard, aggregate_predictions
from app.services.web_retrieval import select_external_passage


def prediction(label):
    return {"label": label, "confidence": .99, "probabilities": {
        k: .99 if k == label else .005 for k in ("supported", "refuted", "neutral")}}


@pytest.mark.parametrize("claim,passage", [
    ("한글은 1443년에 창제되었다.", "한글은 1446년에 반포되었다."),
    ("경복궁은 1395년에 창건되었다.", "경복궁은 1867년에 중건되었다."),
    ("한글은 1443년에 창제되었다.", "한글은 1443년에 창제되었으며 1446년에 반포되었다."),
])
def test_event_mismatch_abstains(claim, passage):
    assert comparison_guard(claim, passage)
    item = ExternalEvidence(title="한글", text=passage, url="https://example.org", score=1)
    assert select_external_passage(claim, item) is None


def test_same_event_different_year_must_reach_nli():
    assert comparison_guard("한글은 1443년에 창제되었다.", "한글은 1446년에 창제되었다.") is None


def test_conflict_abstains_instead_of_highest_probability():
    item = Evidence(id="1", text="test", source="test", score=1)
    result, _, conflict = aggregate_predictions([(prediction("supported"), item), (prediction("refuted"), item)])
    assert result["label"] == "neutral" and conflict


def test_external_answer_search_is_cached_and_used(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, "settings", replace(graph_module.settings, web_validation_enabled=True))
    seen = []
    def search(claim, **kwargs):
        seen.append(claim)
        return SimpleNamespace(items=[ExternalEvidence(title="달", text="달은 암석으로 구성된다.",
            url="https://example.org/moon", score=1)], error=None)
    monkeypatch.setattr(graph_module, "search_external_sources", search)
    state = {"claims": ["달은 암석으로 구성된다."], "evidence": []}
    state.update(graph._retrieve_claim_evidence(state))
    assert "https://example.org/moon" in state["claim_evidence"][state["claims"][0]][0]["source"]
    state.update(graph._retrieve_claim_evidence(state))
    assert len(seen) == 1
    graph.close()


def test_temporal_guard_prevents_model_call(monkeypatch):
    graph = VerificationGraph()
    def fail(*args):
        pytest.fail("Incompatible event must not reach NLI")
    monkeypatch.setattr(graph.nli, "predict", fail)
    claim = "한글은 1443년에 창제되었다."
    item = Evidence(id="1", text="한글은 1446년에 반포되었다.", source="test", score=1)
    state = {"answer": claim, "claims": [claim], "claim_evidence": {claim: [item.model_dump()]}}
    result = graph._verify(state)
    assert result["verdicts"][0]["label"] == "neutral"
    assert result["verdicts"][0]["verification_method"] == "insufficient_evidence"
    graph.close()


def test_unchanged_answer_stops_loop_and_keeps_history(monkeypatch):
    graph = VerificationGraph()
    # Only decisive refutation warrants refinement; neutral now preserves answer.
    monkeypatch.setattr(graph.nli, "predict", lambda *a: prediction("refuted"))
    item = Evidence(id="1", text="달은 자연위성이다.", source="test", score=1).model_dump()
    state = {"answer": "달은 자연위성이다.", "claims": ["달은 자연위성이다."], "iteration": 0,
        "claim_evidence": {"달은 자연위성이다.": [item]}}
    state.update(graph._verify(state))
    assert graph._route_after_verification(state) == "refine"
    state["iteration"] = 1
    state.update(graph._verify(state))
    assert len(state["revision_history"]) == 2
    assert graph._route_after_verification(state) == "human_review"
    assert "변경되지" in state["stop_reason"]
    graph.close()


def test_evaluation_denominators_do_not_hide_unrun_or_errors():
    rows = [{"id":"a", "kind":"error", "result":{}, "human_outcome":"correct"},
        {"id":"b", "kind":"error", "result":None, "error":"HTTP 429"},
        {"id":"c", "kind":"control", "result":{}, "human_outcome":"abstained"},
        {"id":"d", "kind":"control", "result":{}, "human_outcome":None}]
    result = summarize(rows)
    assert result["correction_rate_planned"] == .5
    assert result["correction_rate_judged"] == 1
    assert result["api_errors"] == result["unjudged"] == 1
    assert result["abstention_rate_judged"] == .5
    assert result["complete"] is False


def test_verified_external_support_is_not_hidden_by_unverified_upload(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph.nli, "predict", lambda *a: prediction("supported"))
    claim = "달은 암석으로 구성된다."
    upload = Evidence(id="upload", text=claim, source="uploaded", score=1)
    external = Evidence(id="external", text=claim, source="https://example.org", score=.5)
    state = {"claims": [claim], "answer": claim, "claim_evidence": {claim: [upload.model_dump(), external.model_dump()]},
        "source_verdicts": [{"claim": claim, "evidence_id": "upload", **prediction("neutral")}]}
    result = graph._verify(state)["verdicts"][0]
    assert result["label"] == "supported"
    assert result["evidence"]["id"] == "external"
    graph.close()


def test_claim_limit_is_explicit_and_not_auto_completed(monkeypatch):
    graph = VerificationGraph()
    sentences = [f"주장 {i}입니다." for i in range(21)]
    monkeypatch.setattr(graph.llm, "decompose", lambda _: sentences)
    # Claims must now be grounded in the answer, not a fabricated test-only list.
    state = {"answer": " ".join(sentences), "iteration": 0}
    state.update(graph._decompose(state))
    assert len(state["claims"]) == 20 and state["claims_truncated"]
    state.update(graph._verify(state))
    assert "일부만 검증" in state["stop_reason"]
    assert graph._route_after_verification(state) == "human_review"
    graph.close()


def test_evaluation_dataset_is_balanced_and_unrun():
    rows = json.loads((Path(__file__).parents[2] / "examples/regression-20.json").read_text(encoding="utf-8"))
    result = summarize(rows)
    assert result["planned"] == 20
    assert result["error_cases"] == result["control_cases"] == 10
    assert result["executed"] == result["judged"] == 0
    assert result["correction_rate_judged"] is None


@pytest.mark.parametrize("rows", [
    [{"id":"a", "kind":"error"}, {"id":"a", "kind":"control"}],
    [{"id":"a", "kind":"unknown"}],
    [{"id":"a", "kind":"error", "human_outcome":"supported"}],
])
def test_invalid_grading_is_rejected(rows):
    with pytest.raises(ValueError):
        summarize(rows)
