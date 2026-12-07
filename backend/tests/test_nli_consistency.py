"""Offline tests of decision policy. Model probabilities never mean truth."""
from dataclasses import replace
from types import SimpleNamespace

import pytest
import app.graph as graph_module
from app.graph import VerificationGraph
from app.schemas import ExternalEvidence
from app.services.nli import NLIService, normalize_probabilities
from app.services.web_retrieval import select_external_passage
from app.services.question_coverage import focus_matches, question_requirements


def pred(label):
    return {"label": label, "confidence": .99,
        "probabilities": {k: .99 if k == label else .005 for k in ("supported", "neutral", "refuted")}}


@pytest.mark.parametrize("mapping,expected", [
    ({0: "entailment", 1: "neutral", 2: "contradiction"}, "supported"),
    ({0: "contradiction", 1: "neutral", 2: "entailment"}, "refuted"),
    ({"0": "neutral", "1": "entailment", "2": "contradiction"}, "neutral")])
def test_semantic_labels_not_assumed_index(mapping, expected):
    probabilities = normalize_probabilities(mapping, [.9, .05, .05])
    assert max(probabilities, key=probabilities.get) == expected


@pytest.mark.parametrize("mapping,values", [
    ({0: "LABEL_0", 1: "LABEL_1", 2: "LABEL_2"}, [.9, .05, .05]),
    ({0: "entailment", 1: "entailment", 2: "neutral"}, [.9, .05, .05]),
    ({0: "entailment", 1: "neutral", 2: "contradiction"}, [float("nan"), .05, .05]),
    ({0: "entailment", 1: "neutral", 2: "contradiction"}, [.4, .05, .05])])
def test_ambiguous_mapping_or_probabilities_fail_closed(mapping, values):
    with pytest.raises(ValueError):
        normalize_probabilities(mapping, values)


@pytest.mark.parametrize("forward,reverse,conflict,uncertain", [
    ("refuted", "neutral", False, True), ("neutral", "refuted", False, True),
    ("refuted", "supported", False, True), ("refuted", "refuted", True, False),
    ("supported", "neutral", False, False), ("neutral", "neutral", False, False)])
def test_source_conflict_needs_both_directions(monkeypatch, forward, reverse, conflict, uncertain):
    service = NLIService()
    calls = []
    def predict(a, b):
        calls.append((a, b))
        return pred(forward if (a, b) == ("a", "b") else reverse)
    monkeypatch.setattr(service, "predict", predict)
    result = service.compare_sources("a", "b")
    assert calls == [("a", "b"), ("b", "a")]
    assert result["conflict"] is conflict
    assert result["directional_disagreement"] is uncertain
    assert result["forward"] == pred(forward) and result["reverse"] == pred(reverse)


def test_one_sided_signal_keeps_evidence_and_blocks_auto_completion(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, "settings", replace(graph_module.settings, web_validation_enabled=True))
    left = "호주의 수도는 캔버라입니다."
    right = "오스트레일리아의 수도는 캔버라이다."
    monkeypatch.setattr(graph_module, "search_external_sources", lambda *a, **k: SimpleNamespace(items=[
        ExternalEvidence(title="a", url="https://example.org/a", text=left, score=1),
        ExternalEvidence(title="b", url="https://example.org/b", text=right, score=1)], error=None))
    monkeypatch.setattr(graph.nli, "predict", lambda a, b: pred("refuted" if (a, b) == (left, right) else "neutral"))
    state = {"question": "호주의 수도는?"}
    state.update(graph._retrieve_question_evidence(state))
    assert len(state["question_evidence"]) == 2
    assert state["question_retrieval"][0]["comparison_uncertain"] is True
    assert state["question_retrieval"][0]["status"] == "ready"
    monkeypatch.setattr(graph.nli, "predict", lambda *a: pred("supported"))
    state.update(answer=left, claims=[left], claim_evidence={left: state["question_evidence"]})
    state.update(graph._verify(state))
    assert "비교 방향" in state["stop_reason"]
    assert graph._route_after_verification(state) == "human_review"
    graph.close()


def test_rhetorical_question_embedded_in_statement_is_not_direct_fact():
    sentence = "왜 크지도 않고, 위치도 애매한 캔버라가 호주의 수도가 되었을까...이 부분은 많은 분들이 블로그나 지식인을 통해 설명을 해주셨는데요."
    assert not focus_matches(question_requirements("호주의 수도는?")[0], sentence)


@pytest.mark.parametrize("text", ["호주의 수도는 캔버라입니다.", "캔버라는 오스트레일리아의 수도이다.",
    "호주의 수도는 시드니입니다."])
def test_explicit_capital_relations_not_prejudged_as_true(text):
    assert focus_matches(question_requirements("호주의 수도는?")[0], text)


def test_unrelated_geographical_fact_not_capital_proof():
    item = ExternalEvidence(title="캔버라", url="https://ko.wikipedia.org/wiki/test", score=1,
        text="호주 캔버라는 시드니로부터 286km 떨어진 곳에 자리잡고 있다.")
    assert select_external_passage("호주의 수도는 캔버라입니다.", item) is None


@pytest.mark.parametrize("claim,passage", [("태양은 행성입니다.", "태양은 항성입니다."),
    ("돌고래는 어류입니다.", "돌고래는 포유류입니다.")])
def test_incompatible_classification_is_not_automatically_supported(claim, passage):
    from app.services.verification_policy import comparison_guard
    assert "분류 핵심어 불일치" in comparison_guard(claim, passage)


def test_classification_guard_does_not_confuse_nested_taxonomy_or_subjects():
    from app.services.verification_policy import comparison_guard
    assert comparison_guard("돌고래는 포유류입니다.", "돌고래는 고래목에 속하는 포유류입니다.") is None
    assert comparison_guard("태양은 항성입니다.", "지구는 행성입니다.") is None


def test_classification_guard_prevents_confident_wrong_nli_support(monkeypatch):
    from app.schemas import Evidence
    graph = VerificationGraph()
    monkeypatch.setattr(graph.nli, "predict", lambda *a: pytest.fail("incompatible classes must not reach NLI"))
    claim = "태양은 행성입니다."
    state = {"question": "태양은 행성인가요?", "answer": claim, "claims": [claim],
        "claim_evidence": {claim: [Evidence(id="a", text="태양은 항성입니다.", source="test", score=1).model_dump()]}}
    result = graph._verify(state)
    assert result["verdicts"][0]["label"] == "neutral"
    assert "분류 핵심어" in result["verdicts"][0]["explanation"]
    graph.close()


def test_conflicting_source_classes_are_not_silently_ignored(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, "settings", replace(graph_module.settings, web_validation_enabled=True))
    monkeypatch.setattr(graph_module, "search_external_sources", lambda *a, **k: SimpleNamespace(items=[
        ExternalEvidence(title="a", url="https://example.org/a", text="태양은 항성입니다.", score=1),
        ExternalEvidence(title="b", url="https://example.org/b", text="태양은 행성입니다.", score=1)], error=None))
    monkeypatch.setattr(graph.nli, "predict", lambda *a: pytest.fail("class mismatch must be audited without NLI"))
    result = graph._retrieve_question_evidence({"question": "태양은 항성인가요?"})
    audit = result["question_retrieval"][0]
    assert audit["comparison_uncertain"]
    assert "분류 핵심어 불일치" in audit["comparisons"][0]["guard_reason"]
    graph.close()
