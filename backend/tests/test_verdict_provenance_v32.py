"""Offline synthetic checks for automatic/human verdict separation."""
from copy import deepcopy
import uuid

import pytest

import app.graph as graph_module
from app.graph import VerificationGraph
from app.schemas import ClaimVerdict, VerifyResponse
from app.services.response_delivery import response_delivery
from app.services.review_versions import answer_version, review_version
from app.services.verdict_provenance import (
    annotate_verdicts, apply_human_decisions, completion_kind, has_human_review,
)


def specimen():
    verdict = {
        "id": str(uuid.uuid4()), "claim": "표본은 알파형입니다.",
        "label": "neutral", "confidence": 0.9,
        "probabilities": {"supported": 0.05, "refuted": 0.05, "neutral": 0.9},
        "explanation": "자동 NLI 및 범위 정책에서 보류한 합성 예시",
        "verification_method": "nli", "human_reviewed": False,
        "relation_checks": [{"raw_prediction": {
            "label": "supported", "confidence": 0.99,
            "probabilities": {"supported": 0.99, "refuted": 0.005, "neutral": 0.005}}}],
    }
    return {
        "thread_id": str(uuid.uuid4()), "question": "표본은 무엇인가요?",
        "status": "needs_review", "answer": verdict["claim"], "iteration": 1,
        "verdicts": [verdict], "source_verdicts": [], "answer_coverage": {"status": "answered"},
        "revision_history": [{"iteration": 1, "answer": verdict["claim"], "verdicts": [deepcopy(verdict)]}],
    }


def decisions(state, label="supported"):
    return [{"claim_id": state["verdicts"][0]["id"], "label": label, "comment": "합성 검수 의견"}]


def automatic(verdict):
    return {name: deepcopy(verdict[name]) for name in (
        "label", "confidence", "probabilities", "explanation", "verification_method")}


def legacy_reviewed(state=None, label="supported"):
    original = deepcopy(state or specimen())
    state = deepcopy(original)
    state["status"] = "completed"
    state["verdicts"][0].update(label=label, human_reviewed=True)
    state["revision_history"].append({
        "phase": "human_review", "answer": state["answer"],
        "verdicts": deepcopy(state["verdicts"]), "review_decisions": decisions(state, label),
    })
    return state, original


def test_new_review_captures_policy_result_before_relabeling_and_keeps_comment():
    state = specimen()
    before = deepcopy(state)
    result = review_version(state, decisions(state), answer_version(state["answer"]))
    verdict = result["verdicts"][0]
    assert verdict["label"] == "supported", "effective compatibility label remains human-adjusted"
    assert verdict["automatic_verdict"] == automatic(before["verdicts"][0])
    assert verdict["automatic_verdict"]["label"] == "neutral", "do not substitute raw source NLI prediction"
    assert verdict["human_decision"] == {"label": "supported", "comment": "합성 검수 의견"}
    assert "confidence" not in verdict["human_decision"]
    assert state == before
    assert result["revision_history"][:-1] == before["revision_history"]
    assert result["revision_history"][-1]["verdicts"][0]["automatic_verdict"] == automatic(before["verdicts"][0])


def test_original_snapshot_and_human_history_are_independent_copies():
    state = specimen()
    result = review_version(state, decisions(state))
    result["verdicts"][0]["automatic_verdict"]["probabilities"]["neutral"] = 0
    assert state["verdicts"][0]["probabilities"]["neutral"] == 0.9
    assert result["revision_history"][-1]["verdicts"][0]["automatic_verdict"]["probabilities"]["neutral"] == 0.9


def test_apply_human_decisions_does_not_overwrite_an_existing_original():
    state = specimen()
    original = automatic(state["verdicts"][0])
    state["verdicts"] = apply_human_decisions(state, decisions(state, "refuted"))
    result = apply_human_decisions(state, decisions(state, "supported"))
    assert result[0]["automatic_verdict"] == original
    assert result[0]["human_decision"]["label"] == "supported"


def test_graph_review_preserves_original_without_network_or_model(monkeypatch):
    state = specimen()
    old = deepcopy(state)
    monkeypatch.setattr(graph_module, "interrupt", lambda payload: {"decisions": decisions(state, "refuted")})
    graph = VerificationGraph.__new__(VerificationGraph)
    result = graph._human_review(state)
    verdict = result["verdicts"][0]
    assert verdict["automatic_verdict"] == automatic(old["verdicts"][0])
    assert verdict["human_decision"] == {"label": "refuted", "comment": "합성 검수 의견"}
    assert result["revision_history"][-1]["answer_version"] == answer_version(state["answer"])
    assert state == old


def test_unreviewed_projection_exposes_automatic_only_and_does_not_mutate_state():
    state = specimen()
    before = deepcopy(state)
    projected = annotate_verdicts(state)
    assert projected["verdicts"][0]["automatic_verdict"] == automatic(state["verdicts"][0])
    assert projected["verdicts"][0]["human_decision"] is None
    assert state == before
    assert projected["revision_history"] == state["revision_history"]


def test_legacy_review_recovers_original_only_from_matching_pre_human_snapshot():
    state, original = legacy_reviewed()
    before = deepcopy(state)
    verdict = annotate_verdicts(state)["verdicts"][0]
    assert verdict["label"] == "supported"
    assert verdict["automatic_verdict"] == automatic(original["verdicts"][0])
    assert verdict["human_decision"] == {"label": "supported", "comment": "합성 검수 의견"}
    assert state == before


def test_legacy_review_without_history_does_not_infer_original_from_probabilities():
    state, _ = legacy_reviewed()
    state["revision_history"] = []
    verdict = annotate_verdicts(state)["verdicts"][0]
    assert verdict["automatic_verdict"] is None
    assert verdict["human_decision"] == {"label": "supported", "comment": ""}
    assert verdict["probabilities"]["neutral"] == 0.9, "legacy fields preserved but not reinterpreted"


@pytest.mark.parametrize("mismatch", ["id", "claim", "answer", "answer_version", "human_flag", "human_phase", "human_action"])
def test_legacy_original_rejects_mismatched_or_post_human_snapshots(mismatch):
    state, _ = legacy_reviewed()
    step = state["revision_history"][0]
    if mismatch == "id":
        step["verdicts"][0]["id"] = "another-claim-id"
    elif mismatch == "claim":
        step["verdicts"][0]["claim"] = "표본은 베타형입니다."
    elif mismatch == "answer":
        step["answer"] = "이전 답변 버전"
    elif mismatch == "answer_version":
        step["answer_version"] = "0" * 64
    elif mismatch == "human_flag":
        step["verdicts"][0]["human_reviewed"] = True
    elif mismatch == "human_phase":
        step["phase"] = "human_review"
    elif mismatch == "human_action":
        step["decision"] = {"action": "human_review_completed"}
    assert annotate_verdicts(state)["verdicts"][0]["automatic_verdict"] is None


def test_conflicting_historical_originals_are_unknown_not_arbitrarily_selected():
    state, _ = legacy_reviewed()
    conflicting = deepcopy(state["revision_history"][0])
    conflicting["verdicts"][0]["label"] = "refuted"
    state["revision_history"].insert(1, conflicting)
    assert annotate_verdicts(state)["verdicts"][0]["automatic_verdict"] is None


def test_new_human_history_can_restore_original_after_database_projection_drops_new_columns():
    state = specimen()
    reviewed = review_version(state, decisions(state))
    stored = deepcopy(reviewed)
    stored["verdicts"][0].pop("automatic_verdict")
    stored["verdicts"][0].pop("human_decision")
    stored["revision_history"] = stored["revision_history"][-1:]
    restored = annotate_verdicts(stored)["verdicts"][0]
    assert restored["automatic_verdict"] == automatic(state["verdicts"][0])
    assert restored["human_decision"]["comment"] == "합성 검수 의견"


def test_explicit_original_is_preserved_when_effective_human_label_changes():
    state = specimen()
    original = automatic(state["verdicts"][0])
    state["verdicts"][0].update(label="refuted", human_reviewed=True,
                               automatic_verdict=original, human_decision={"label": "refuted", "comment": "직접 의견"})
    state["revision_history"] = []
    projected = annotate_verdicts(state)["verdicts"][0]
    assert projected["automatic_verdict"] == original
    assert projected["human_decision"]["label"] == "refuted"


@pytest.mark.parametrize("label", ["supported", "refuted", "neutral"])
@pytest.mark.parametrize("representation", ["dict", "pydantic"])
def test_human_completion_is_never_reported_as_automatic(label, representation):
    state = specimen()
    result = review_version(state, decisions(state, label))
    verdicts = result["verdicts"]
    if representation == "pydantic":
        verdicts = [ClaimVerdict.model_validate(v) for v in verdicts]
    assert has_human_review(verdicts)
    assert completion_kind("completed", verdicts, result["answer_coverage"]) == "human_reviewed"
    delivery = response_delivery("completed", result["answer"], verdicts, result["answer_coverage"])
    assert delivery["fact_answer_available"]
    assert delivery["automatic_verification_completed"] is False
    response = VerifyResponse.model_validate(result).model_dump()
    assert response["completion_kind"] == "human_reviewed"
    assert response["response_delivery"]["automatic_verification_completed"] is False


def test_explicit_human_decision_blocks_automation_without_legacy_boolean():
    state = specimen()
    state["status"] = "completed"
    state["verdicts"][0]["human_decision"] = {"label": "supported", "comment": "명시적 검수"}
    response = VerifyResponse.model_validate(state).model_dump()
    assert response["verdicts"][0]["human_reviewed"] is False
    assert response["completion_kind"] == "human_reviewed"
    assert response["response_delivery"]["automatic_verification_completed"] is False


def test_auto_pending_provisional_and_no_answer_use_same_central_completion_policy():
    state = specimen()
    state["status"] = "completed"
    projected = annotate_verdicts(state)
    response = VerifyResponse.model_validate(projected).model_dump()
    assert response["completion_kind"] == "automatic_verified"
    assert response["response_delivery"]["automatic_verification_completed"] is True
    projected["answer_coverage"]["web_corroboration"] = {"requires_human_review": True}
    response = VerifyResponse.model_validate(projected).model_dump()
    assert response["completion_kind"] == "pending_review"
    assert response["response_delivery"]["automatic_verification_completed"] is False
    assert completion_kind("no_claims", []) == "no_verifiable_answer"
    assert completion_kind("abstained", []) == "unverifiable_closed"


def test_projection_handles_pydantic_verdict_without_losing_metadata():
    state = specimen()
    reviewed = review_version(state, decisions(state))
    reviewed["verdicts"] = [ClaimVerdict.model_validate(reviewed["verdicts"][0])]
    projected = annotate_verdicts(reviewed)
    assert projected["verdicts"][0]["automatic_verdict"] == automatic(state["verdicts"][0])
    assert projected["verdicts"][0]["human_decision"]["comment"] == "합성 검수 의견"


def test_authoritative_database_review_wins_over_stale_explicit_and_history_metadata():
    state = specimen()
    reviewed = review_version(state, decisions(state, "supported"))
    claim_id = reviewed["verdicts"][0]["id"]
    reviewed["reviews"] = [
        {"id": "a", "run_id": reviewed["thread_id"], "claim_id": claim_id,
         "human_label": "refuted", "comment": "최신 DB 의견", "created_at": "2026-11-02T10:00:00Z"},
        {"id": "z", "run_id": reviewed["thread_id"], "claim_id": claim_id,
         "human_label": "neutral", "comment": "이전 DB 의견", "created_at": "2026-11-02T09:00:00Z"},
    ]
    before = deepcopy(reviewed)
    verdict = annotate_verdicts(reviewed)["verdicts"][0]
    assert verdict["human_decision"] == {"label": "refuted", "comment": "최신 DB 의견"}
    assert verdict["label"] == "refuted"
    assert verdict["automatic_verdict"] == automatic(state["verdicts"][0])
    assert reviewed == before


def test_same_timestamp_database_reviews_use_id_as_deterministic_tiebreaker():
    state = specimen()
    state["reviews"] = [
        {"id": "002", "claim_id": state["verdicts"][0]["id"], "human_label": "refuted",
         "comment": "두 번째", "created_at": "2026-11-02T10:00:00+00:00"},
        {"id": "001", "claim_id": state["verdicts"][0]["id"], "human_label": "supported",
         "comment": "첫 번째", "created_at": "2026-11-02T10:00:00+00:00"},
    ]
    verdict = annotate_verdicts(state)["verdicts"][0]
    assert verdict["human_decision"] == {"label": "refuted", "comment": "두 번째"}
    assert verdict["human_reviewed"] is True


def test_same_timestamp_database_review_ids_sort_numerically_not_lexically():
    state = specimen()
    state['reviews'] = [
        {'id':'9','claim_id':state['verdicts'][0]['id'],'human_label':'refuted',
         'comment':'older','created_at':'2026-11-02T10:00:00Z'},
        {'id':'10','claim_id':state['verdicts'][0]['id'],'human_label':'supported',
         'comment':'newer','created_at':'2026-11-02T10:00:00Z'}]
    assert annotate_verdicts(state)['verdicts'][0]['human_decision'] == {'label':'supported','comment':'newer'}


def test_stale_false_review_flag_with_database_review_does_not_create_automatic_original():
    state = specimen()
    state["status"] = "completed"
    state["revision_history"] = []
    state["verdicts"][0].update(label="supported", human_reviewed=False)
    state["reviews"] = [{"id": "r1", "run_id": state["thread_id"],
                         "claim_id": state["verdicts"][0]["id"], "human_label": "supported", "comment": "DB 검수"}]
    verdict = annotate_verdicts(state)["verdicts"][0]
    assert verdict["automatic_verdict"] is None
    assert verdict["human_reviewed"] is True
    assert verdict["human_decision"] == {"label": "supported", "comment": "DB 검수"}
    assert completion_kind("completed", [verdict]) == "human_reviewed"


def test_human_history_alone_with_stale_false_flag_does_not_fabricate_original():
    state = specimen()
    state['status'] = 'completed'
    state['verdicts'][0].update(label='supported',human_reviewed=False)
    state['revision_history'] = [{'phase':'human_review','answer':state['answer'],
        'verdicts':[deepcopy(state['verdicts'][0])],
        'review_decisions':[{'claim_id':state['verdicts'][0]['id'],'label':'supported','comment':'historic human choice'}]}]
    result = annotate_verdicts(state)['verdicts'][0]
    assert result['human_reviewed']
    assert result['automatic_verdict'] is None
    assert result['human_decision'] == {'label':'supported','comment':'historic human choice'}
    assert completion_kind('completed',[result]) == 'human_reviewed'


def test_database_row_from_other_run_or_claim_is_ignored():
    state = specimen()
    claim_id = state["verdicts"][0]["id"]
    state["reviews"] = [
        {"id": "r1", "run_id": "another-run", "claim_id": claim_id, "human_label": "refuted"},
        {"id": "r2", "run_id": state["thread_id"], "claim_id": "another-claim", "human_label": "refuted"},
    ]
    verdict = annotate_verdicts(state)["verdicts"][0]
    assert verdict["human_reviewed"] is False
    assert verdict["human_decision"] is None
    assert verdict["automatic_verdict"] == automatic(state["verdicts"][0])


def test_database_run_id_column_can_identify_parent_when_thread_id_is_not_projected():
    state = specimen()
    state["id"] = uuid.UUID(state.pop("thread_id"))
    state["reviews"] = [{"id": "r1", "run_id": state["id"], "claim_id": state["verdicts"][0]["id"],
                         "human_label": "refuted", "comment": "DB의 id 컬럼으로 연결"}]
    assert annotate_verdicts(state)["verdicts"][0]["human_decision"]["label"] == "refuted"


@pytest.mark.parametrize("history", [None, {}, "invalid", [None, [], "invalid"],
                                      [{"answer": "표본은 알파형입니다.", "verdicts": None}]])
def test_malformed_history_is_unknown_instead_of_raising(history):
    state, _ = legacy_reviewed()
    state["revision_history"] = history
    state["reviews"] = None
    verdict = annotate_verdicts(state)["verdicts"][0]
    assert verdict["automatic_verdict"] is None
    assert verdict["human_reviewed"] is True


@pytest.mark.parametrize("key,value", [("decision", []), ("decision", "invalid"),
                                       ("review_decisions", {}), ("reviewed_claim_ids", "invalid")])
def test_malformed_history_review_markers_cannot_certify_a_pre_human_original(key, value):
    state, _ = legacy_reviewed()
    state["revision_history"][0][key] = value
    assert annotate_verdicts(state)["verdicts"][0]["automatic_verdict"] is None


def test_malformed_authoritative_review_still_blocks_automatic_completion():
    state = specimen()
    state["revision_history"] = None
    state["reviews"] = [None, {"id": "r1", "run_id": state["thread_id"],
                               "claim_id": state["verdicts"][0]["id"], "human_label": None,
                               "created_at": {"invalid": "timestamp"}}]
    verdict = annotate_verdicts(state)["verdicts"][0]
    assert verdict["automatic_verdict"] is None
    assert verdict["human_decision"] is None
    assert verdict["human_reviewed"] is True
    assert completion_kind("completed", [verdict]) == "human_reviewed"
