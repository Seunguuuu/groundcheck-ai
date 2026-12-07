"""Synthetic, offline regression tests for complete answer-to-claim coverage.

These tests do not establish factual accuracy. They ensure no answer fragment
can receive automatic completion without being included in a checked claim.
"""
import json
import uuid
from types import SimpleNamespace

import pytest

from app.graph import VerificationGraph
from app.services.claim_coverage import audit_claim_coverage, complete_answer_claims
from app.services.llm import LLMService


FIRST = "프랑스의 수도는 파리이다."
OMITTED = "달의 주성분은 치즈이다."
QUESTION = "프랑스의 수도는 어디인가요?"


def llm_with_decomposition(monkeypatch, proposed):
    service = LLMService()
    service._model = object()
    calls = []

    def invoke(*args, **kwargs):
        calls.append((args, kwargs))
        return json.dumps(proposed, ensure_ascii=False)

    monkeypatch.setattr(service, "_invoke", invoke)
    return service, calls


def supported(claim):
    return {
        "id": "claim-" + str(len(claim)),
        "claim": claim,
        "label": "supported",
        "confidence": 0.99,
        "probabilities": {"supported": 0.99, "refuted": 0.005, "neutral": 0.005},
        "verification_method": "nli",
    }


def routing_state(answer, claims, verdict_claims=None):
    return {
        "question": QUESTION,
        "answer": answer,
        "claims": claims,
        "verdicts": [supported(c) for c in (claims if verdict_claims is None else verdict_claims)],
        "iteration": 99,
        "answer_coverage": {"status": "answered", "issues": [], "scope_issues": []},
    }


def lightweight_graph():
    # Bypass startup entirely: no model warmup, checkpoint initialization or API.
    graph = VerificationGraph.__new__(VerificationGraph)
    graph.llm = SimpleNamespace(select_question_sentences=lambda *args: [], provider="offline-test")
    graph.nli = SimpleNamespace(predict=lambda premise, hypothesis: supported(hypothesis))
    return graph


def test_lowered_support_threshold_preserves_completion_gates(monkeypatch):
    from dataclasses import replace
    from app import graph as graph_module
    monkeypatch.setattr(graph_module, 'settings', replace(graph_module.settings, nli_auto_support_min_confidence=.78))
    graph = lightweight_graph()
    state = routing_state(FIRST, [FIRST])
    verdict = {**state['verdicts'][0], 'verification_method':'nli', 'confidence':.79,
               'evidence':{'source_type':'government', 'source_url':'https://example.gov/record', 'score':.9}}
    assert graph._route_after_verification({**state, 'verdicts':[verdict]}) == 'complete'
    for result in [{**verdict, 'confidence':.77}, {**verdict, 'label':'neutral'},
                   {**verdict, 'evidence':None}, {**verdict, 'verification_method':'conflicting_evidence'},
                   {**verdict, 'evidence':{**verdict['evidence'], 'source_type':'web'}}]:
        assert graph._route_after_verification({**state, 'verdicts':[result]}) == 'human_review'


def test_model_cannot_omit_false_second_sentence(monkeypatch):
    answer = FIRST + " " + OMITTED
    service, calls = llm_with_decomposition(monkeypatch, [FIRST])
    claims = service.decompose(answer)
    assert claims == [FIRST, OMITTED]
    assert audit_claim_coverage(answer, claims)["complete"]
    assert len(calls) == 1, "local coverage repair must not spend another provider call"


@pytest.mark.parametrize(
    "answer, fragment",
    [
        (
            "공기 저항이 없다면 두 물체는 같은 가속도로 떨어집니다.",
            "두 물체는 같은 가속도로 떨어집니다.",
        ),
        (
            "지구는 평평한 천체라는 주장은 사실이 아닙니다.",
            "지구는 평평한 천체",
        ),
        (
            "일부 금속은 자석에 붙지만 모든 금속이 자석에 붙는 것은 아닙니다.",
            "모든 금속이 자석에 붙는 것",
        ),
        (
            "이 실험에서만 물질의 농도는 3퍼센트로 측정되었습니다.",
            "물질의 농도는 3퍼센트로 측정되었습니다.",
        ),
    ],
)
def test_partial_sentence_never_drops_condition_or_negation(monkeypatch, answer, fragment):
    assert fragment in answer
    assert not audit_claim_coverage(answer, [fragment])["complete"]
    service, _ = llm_with_decomposition(monkeypatch, [fragment])
    assert service.decompose(answer) == [answer]
    assert complete_answer_claims(answer, [fragment]) == [answer]


def test_disjoint_fragments_cannot_collectively_hide_sentence_context():
    answer = "조건을 충족한 경우에만 표본은 3개이며 그렇지 않으면 4개입니다."
    fragments = ["표본은 3개", "4개입니다."]
    assert not audit_claim_coverage(answer, fragments)["complete"]
    assert complete_answer_claims(answer, fragments) == [answer]


def test_empty_model_array_cannot_erase_a_factual_answer(monkeypatch):
    service, calls = llm_with_decomposition(monkeypatch, [])
    claims = service.decompose(FIRST)
    assert claims == [FIRST]
    assert len(calls) == 1


def test_short_factual_sentence_is_not_dropped_by_length_filter(monkeypatch):
    short_fact = "해는 별."
    assert len(short_fact) == 5
    answer = FIRST + " " + short_fact
    service, _ = llm_with_decomposition(monkeypatch, [FIRST])
    assert service.decompose(answer) == [FIRST, short_fact]
    assert not audit_claim_coverage(answer, [FIRST])["complete"]


@pytest.mark.parametrize("numeric_fact", ["7.", "3.14", "1,000", "100%", "−5 ℃", "10⁻³"])
def test_numeric_answers_remain_verification_targets(monkeypatch, numeric_fact):
    service, _ = llm_with_decomposition(monkeypatch, [])
    assert service.decompose(numeric_fact) == [numeric_fact]
    assert not audit_claim_coverage(numeric_fact, [])["complete"]
    answer = FIRST + " " + numeric_fact
    assert not audit_claim_coverage(answer, [FIRST])["complete"]


def test_decimal_with_unit_is_not_split_or_stripped():
    answer = "표본의 길이는 3.14 cm입니다."
    assert complete_answer_claims(answer, ["3.14 cm"]) == [answer]
    assert not audit_claim_coverage(answer, ["3.14 cm"])["complete"]


def test_newline_does_not_detach_a_condition_from_its_predicate():
    answer = "기압이 1기압일 때에만\n이 온도에서 표본이 끓습니다."
    fragment = "이 온도에서 표본이 끓습니다."
    assert complete_answer_claims(answer, [fragment]) == [answer]
    assert not audit_claim_coverage(answer, [fragment])["complete"]


@pytest.mark.parametrize("prefix", ["예. ", "네, ", "아니요. ", "아니오, "])
def test_polar_response_particle_does_not_become_an_extra_claim(monkeypatch, prefix):
    fact = "표본은 알파형에 해당하지 않습니다."
    answer = prefix + fact
    service, _ = llm_with_decomposition(monkeypatch, [answer])
    claims = service.decompose(answer)
    assert claims == [fact]
    assert audit_claim_coverage(answer, claims)["complete"]


def test_mixed_uncertainty_and_fact_sentence_is_not_dropped():
    answer = "서울은 대한민국의 수도이며 다른 행성의 생명체 존재 여부는 확인할 수 없습니다."
    claims = complete_answer_claims(answer, [])
    assert claims == [answer]
    assert not audit_claim_coverage(answer, [])["complete"]


@pytest.mark.parametrize('answer', ['네 개의 면이 있습니다.', '∞', '∅'])
def test_quantity_prefix_and_symbol_only_answers_are_not_dropped(answer):
    assert complete_answer_claims(answer, []) == [answer]
    assert not audit_claim_coverage(answer, [])["complete"]


def test_korean_quantity_is_not_trimmed_into_a_supported_fragment():
    answer = '네 개의 면이 있습니다.'
    fragment = '개의 면이 있습니다.'
    assert not audit_claim_coverage(answer, [fragment])["complete"]
    assert complete_answer_claims(answer, [fragment]) == [answer]


def test_pure_yes_no_and_absence_notice_can_be_excluded():
    for text in ("예.", "아니요.", "질문에 직접 답할 충분한 검증 근거를 찾지 못해 답변을 생성하지 않았습니다."):
        assert complete_answer_claims(text, []) == []
        assert audit_claim_coverage(text, [])["complete"]


def test_coverage_contains_exact_uncovered_source_offsets():
    answer = FIRST + "\n" + OMITTED
    audit = audit_claim_coverage(answer, [FIRST])
    assert audit["complete"] is False
    assert audit["issues"]
    assert any(OMITTED in item["text"] for item in audit["uncovered_spans"])
    for span in audit["uncovered_spans"]:
        assert answer[span["start"]:span["end"]] == span["text"]
    assert audit["answer_sha256"] != audit_claim_coverage(FIRST, [FIRST])["answer_sha256"]
    assert audit["claims_sha256"] != audit_claim_coverage(answer, [FIRST, OMITTED])["claims_sha256"]


def test_more_than_200_sentences_are_not_silently_erased(monkeypatch):
    sentences = [f"표본 {index}의 상태는 알파형으로 기록되었습니다." for index in range(205)]
    answer = " ".join(sentences)
    service, _ = llm_with_decomposition(monkeypatch, sentences[:1])
    claims = service.decompose(answer)
    assert claims == sentences
    assert audit_claim_coverage(answer, claims)["complete"]
    assert not audit_claim_coverage(answer, claims[:200])["complete"]


def test_graph_twenty_claim_cap_stays_explicit_and_cannot_complete():
    sentences = [f"표본 {index}의 상태는 알파형으로 기록되었습니다." for index in range(21)]
    answer = " ".join(sentences)
    graph = lightweight_graph()
    graph.llm.decompose = lambda text: sentences
    decomposed = graph._decompose({"answer": answer})
    assert len(decomposed["claims"]) == 20
    assert decomposed["claims_truncated"] is True
    state = {**routing_state(answer, decomposed["claims"]), **decomposed}
    assert graph._route_after_verification(state) == "human_review"


def test_source_quote_omission_is_repaired_or_blocked():
    answer = FIRST + " " + OMITTED
    graph = lightweight_graph()
    graph.llm.decompose = lambda text: pytest.fail("source_quote must not invoke another model")
    decomposed = graph._decompose({"answer": answer, "answer_mode": "source_quote", "quoted_claims": [FIRST]})
    if not audit_claim_coverage(answer, decomposed["claims"])["complete"]:
        state = {**routing_state(answer, decomposed["claims"]), **decomposed}
        assert graph._route_after_verification(state) != "complete"


@pytest.mark.parametrize("metadata", [None, "stale", "forged"])
def test_graph_gate_recomputes_current_answer_coverage(metadata):
    graph = lightweight_graph()
    state = routing_state(FIRST + " " + OMITTED, [FIRST])
    if metadata:
        audit = audit_claim_coverage(FIRST, [FIRST])
        if metadata == "forged":
            audit = audit_claim_coverage(state["answer"], state["claims"])
            audit.update(complete=True, uncovered_spans=[], issues=[])
        state["claim_coverage"] = audit
        state["answer_coverage"]["claim_coverage"] = audit
    assert graph._route_after_verification(state) == "human_review"


def test_gate_checks_actual_verdicts_not_only_claims_list():
    graph = lightweight_graph()
    answer = FIRST + " " + OMITTED
    state = routing_state(answer, [FIRST, OMITTED], verdict_claims=[FIRST])
    audit = audit_claim_coverage(answer, state["claims"])
    assert audit["complete"]
    state["claim_coverage"] = audit
    state["answer_coverage"]["claim_coverage"] = audit
    assert graph._route_after_verification(state) == "human_review"


def test_valid_complete_answer_can_still_finish_without_cached_audit():
    graph = lightweight_graph()
    assert graph._route_after_verification(routing_state(FIRST, [FIRST])) == "complete"


def test_verify_audits_missing_second_fact_without_calling_a_provider():
    graph = lightweight_graph()
    state = routing_state(FIRST + " " + OMITTED, [FIRST])
    state["claim_evidence"] = {FIRST: [{"id": "fixture-source", "text": FIRST, "source": "SYNTHETIC FIXTURE ONLY", "score": 1.0}]}
    result = graph._verify(state)
    assert result["verdicts"][0]["label"] == "supported"
    assert result["answer_coverage"]["claim_coverage"]["complete"] is False
    assert graph._route_after_verification({**state, **result}) == "human_review"


def test_full_graph_never_completes_omitted_unsupported_second_sentence(monkeypatch):
    graph = VerificationGraph()
    answer = FIRST + ' ' + OMITTED
    # conftest disables web/API/model loading; this is a fully synthetic run.
    monkeypatch.setattr(graph.llm, 'generate', lambda *args: answer)
    monkeypatch.setattr(graph.llm, 'refine', lambda *args: answer)
    monkeypatch.setattr(graph.llm, 'decompose', lambda *args: [FIRST])
    seen = []

    def predict(premise, hypothesis):
        seen.append(hypothesis)
        return supported(hypothesis) if hypothesis == FIRST else {
            'label': 'neutral', 'confidence': .99,
            'probabilities': {'supported': .005, 'refuted': .005, 'neutral': .99}}

    monkeypatch.setattr(graph.nli, 'predict', predict)
    try:
        result = graph.invoke({'thread_id': str(uuid.uuid4()), 'question': QUESTION,
            'document_text': FIRST, 'document_name': 'SYNTHETIC ONLY'})
        assert result['status'] == 'needs_review'
        assert [v['claim'] for v in result['verdicts']] == [FIRST, OMITTED]
        assert result['answer_coverage']['claim_coverage']['complete']
        assert result['verdicts'][1]['label'] != 'supported'
        assert FIRST in seen
    finally:
        graph.close()
