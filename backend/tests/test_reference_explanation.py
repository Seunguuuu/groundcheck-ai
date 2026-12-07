from copy import deepcopy
from types import SimpleNamespace
import pytest
from app.services.reference_explanation import attach_reference_explanation
from app.services.llm import LLMService

def state(question="태양계 행성은 몇 개인가요?"):
    return {"question": question, "answer": "근거 부족", "status": "no_claims", "verdicts": [],
            "question_evidence": [], "answer_coverage": {"status": "abstained"}, "revision_history": []}

def test_reference_never_changes_verified_fields_or_mutates_input():
    original = state(); before = deepcopy(original)
    result = attach_reference_explanation(original, SimpleNamespace(reference_explanation=lambda q: "태양계의 행성은 8개입니다."))
    assert original == before
    assert {k: v for k, v in result.items() if k != "answer_coverage"} == {k: v for k, v in before.items() if k != "answer_coverage"}
    item = result["answer_coverage"]["reference_explanation"]
    assert item["status"] == "unverified"
    assert not item["included_in_verification"] and not item["usable_as_evidence"]

@pytest.mark.parametrize("question", ["내 책상 상자에 물이 몇 리터?", "가상의 별 구성은?", "2035년 날씨는?", "복용 용량은?", "제가 만든 새는 야행성?"])
def test_known_unsafe_scope_has_no_generation(question):
    def fail(q): raise AssertionError("must not generate")
    original = state(question)
    assert attach_reference_explanation(original, SimpleNamespace(reference_explanation=fail)) is original

def test_conflicts_and_existing_claims_are_not_explained_away():
    def fail(q): raise AssertionError("must not generate")
    llm = SimpleNamespace(reference_explanation=fail)
    for key, value in [("verdicts", [{"label": "refuted"}]), ("answer_coverage", {"retrieval": [{"status": "conflict"}]})]:
        original = {**state(), key: value}
        assert attach_reference_explanation(original, llm) is original

def test_optional_failure_preserves_result_and_hides_error():
    def fail(q): raise RuntimeError("secret-key")
    result = attach_reference_explanation(state(), SimpleNamespace(reference_explanation=fail))
    assert result["status"] == "no_claims"
    assert result["answer_coverage"]["reference_explanation"]["status"] == "unavailable"
    assert "secret-key" not in str(result)

@pytest.mark.parametrize("text", ["", "x"*1401, "출처 https://invented.example"])
def test_empty_oversized_or_linked_explanations_are_rejected(text):
    original = state()
    assert attach_reference_explanation(original, SimpleNamespace(reference_explanation=lambda q: text)) is original

@pytest.mark.parametrize("raw,expected", [('{"can_offer":true,"text":"8개입니다."}', "8개입니다."), ('{"can_offer":false,"text":"8개"}', ''), ('not JSON', ''), ('[]','')])
def test_llm_reference_contract(raw, expected):
    llm = LLMService.__new__(LLMService); llm._model = object()
    llm._invoke = lambda *a, **kw: raw
    assert llm.reference_explanation("행성 개수?") == expected
