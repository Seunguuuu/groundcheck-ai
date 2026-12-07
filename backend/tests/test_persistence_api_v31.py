"""Offline API tests: persistence retries must not rerun paid verification.

The repository and entire verification graph are in-memory fakes. No local or
remote database, model weights, LLM or search provider is contacted.
"""
from copy import deepcopy
from types import SimpleNamespace
import uuid

import pytest
from fastapi.testclient import TestClient

import app.main as api
from app.services.review_versions import answer_version


ANSWER = "표본의 상태는 알파형입니다."


def final_state(status="completed", *, human_reviewed=False):
    verdicts = [] if status == "no_claims" else [{
        "id": str(uuid.uuid4()), "claim": ANSWER, "label": "supported", "confidence": 0.99,
        "probabilities": {"supported": 0.99, "refuted": 0.005, "neutral": 0.005},
        "explanation": "Synthetic fixture, not a real model result.", "human_reviewed": human_reviewed,
    }]
    return {
        "question": "표본의 상태는 무엇인가요?", "status": status,
        "answer": ANSWER, "iteration": 1, "initial_answer": "초기 표본 답변입니다.",
        "stop_reason": "오프라인 저장 재시도 검증용",
        "answer_coverage": {"status": "answered", "pipeline_version": "synthetic-v31"},
        "verdicts": verdicts, "source_verdicts": [], "question_evidence": [],
        "revision_history": [{"iteration": 1, "answer": ANSWER, "verdicts": deepcopy(verdicts)}],
    }


class FakeRepository:
    def __init__(self):
        self.enabled = True
        self.rows = {}
        self.saved = []
        self.get_calls = []
        self.save_results = [False]
        self.read_error = None
        self.last_error = None
        self.availability = "available"

    def initialize(self):
        return self.enabled

    def status(self):
        return {"enabled": self.enabled,
                "availability": self.availability if self.enabled else "disabled",
                "schema_ready": self.enabled, "last_error": deepcopy(self.last_error)}

    def probe(self):
        return self.status()

    def get_run(self, run_id):
        self.get_calls.append(str(run_id))
        if self.read_error:
            raise self.read_error
        return deepcopy(self.rows.get(str(run_id)))

    def save_run(self, state):
        self.saved.append(deepcopy(state))
        ok = self.save_results.pop(0) if self.save_results else False
        if ok:
            self.rows[str(state["thread_id"])] = deepcopy(state)
            self.availability = "available"
            self.last_error = None
        else:
            self.availability = "unavailable"
            self.last_error = {"operation": "save_run", "kind": "connection", "retryable": True}
        return ok

    def review_saved_run(self, *args, **kwargs):
        pytest.fail("a persistence-only retry must never replay human review")

    def save_reviews(self, *args, **kwargs):
        pytest.fail("a persistence-only retry must never append human review decisions")


class FakeGraph:
    def __init__(self):
        self.result = final_state()
        self.invocations = []
        self.snapshot_reads = []
        self.graph = SimpleNamespace(get_state=self.get_state)

    def invoke(self, state):
        if self.invocations:
            pytest.fail("persistence retry must not repeat verification")
        self.invocations.append(deepcopy(state))
        return deepcopy(self.result)

    def resume(self, *args, **kwargs):
        pytest.fail("persistence retry must not resume a graph or regenerate an answer")

    def get_state(self, config):
        self.snapshot_reads.append(deepcopy(config))
        # Intentionally different from the final HTTP result: the API must not
        # persist an intermediate checkpoint in place of the finished answer.
        return SimpleNamespace(values={"answer": "미완료 내부 체크포인트"}, next=("generate",))

    def close(self):
        pass


@pytest.fixture
def harness(monkeypatch):
    repo, graph = FakeRepository(), FakeGraph()
    monkeypatch.setattr(api, "repository", repo)
    monkeypatch.setattr(api, "VerificationGraph", lambda: graph)
    monkeypatch.setattr(api, "verification_graph", None)
    if hasattr(api, "pending_runs"):
        api.pending_runs.clear()
    with TestClient(api.app) as client:
        yield SimpleNamespace(client=client, repo=repo, graph=graph)
    if hasattr(api, "pending_runs"):
        api.pending_runs.clear()


def prime_failed_save(harness):
    response = harness.client.post("/verify", json={"question": "표본의 상태는 무엇인가요?"})
    assert response.status_code == 200
    result = response.json()
    assert result["persisted"] is False
    assert result["answer"] == harness.graph.result["answer"]
    assert len(harness.graph.invocations) == 1
    return result


def retry(harness, original, body=None):
    return harness.client.post(f"/verify/{original['thread_id']}/persist", json={} if body is None else body)


def test_verify_returns_answer_and_retryable_warning_when_save_fails(harness):
    original = prime_failed_save(harness)
    assert original["status"] == "completed"
    assert original["persistence"]["status"] == "failed"
    assert original["persistence"]["retryable"] is True
    assert original["persistence"]["message"]


def test_retry_persists_same_final_state_without_any_graph_execution(harness):
    original = prime_failed_save(harness)
    attempted = deepcopy(harness.repo.saved[0])
    harness.repo.save_results = [True]
    response = retry(harness, original, {"expected_answer_version": original["answer_version"]})
    assert response.status_code == 200
    data = response.json()
    assert data["thread_id"] == original["thread_id"]
    assert data["persisted"] is True
    assert data["persistence"]["status"] == "saved"
    assert data["persistence"]["retryable"] is False
    assert harness.repo.saved[-1] == attempted
    assert len(harness.graph.invocations) == 1
    assert harness.graph.snapshot_reads == []


def test_retry_keeps_post_graph_advisory_and_does_not_take_intermediate_checkpoint(harness):
    harness.graph.result = final_state("no_claims")
    advisory = {"status": "unverified", "text": "검증되지 않은 참고 답변입니다.",
                "origin": "llm_prior_knowledge", "included_in_verification": False, "usable_as_evidence": False}
    harness.graph.result["answer_coverage"]["reference_explanation"] = advisory
    original = prime_failed_save(harness)
    harness.repo.save_results = [True]
    assert retry(harness, original).status_code == 200
    saved = harness.repo.saved[-1]
    assert saved["answer_coverage"]["reference_explanation"] == advisory
    assert saved["status"] == "no_claims"
    assert harness.graph.snapshot_reads == []


def test_review_pending_result_remains_review_pending_on_storage_retry(harness):
    harness.graph.result = final_state("needs_review")
    original = prime_failed_save(harness)
    harness.repo.save_results = [True]
    assert retry(harness, original).status_code == 200
    assert harness.repo.saved[-1]["status"] == "needs_review"
    assert not harness.repo.saved[-1]["verdicts"][0]["human_reviewed"]


def test_failed_retry_is_visible_and_retains_original_for_later_retry(harness):
    original = prime_failed_save(harness)
    harness.repo.save_results = [False, True]
    first = retry(harness, original)
    assert first.status_code == 200
    assert first.json()["persisted"] is False
    assert first.json()["persistence"]["status"] == "failed"
    assert first.json()["persistence"]["retryable"] is True
    second = retry(harness, original)
    assert second.status_code == 200 and second.json()["persisted"] is True
    assert len(harness.graph.invocations) == 1


def test_repeated_success_is_idempotent_and_never_overwrites_saved_result(harness):
    original = prime_failed_save(harness)
    harness.repo.save_results = [True]
    assert retry(harness, original).json()["persisted"] is True
    save_count = len(harness.repo.saved)
    response = retry(harness, original)
    assert response.status_code == 200 and response.json()["persisted"] is True
    assert len(harness.repo.saved) == save_count
    assert len(harness.graph.invocations) == 1


def test_ambiguous_commit_is_detected_from_existing_row_without_another_write(harness):
    original = prime_failed_save(harness)
    # Simulate commit succeeding on the DB while its acknowledgement was lost.
    harness.repo.rows[original["thread_id"]] = deepcopy(harness.repo.saved[0])
    before = len(harness.repo.saved)
    response = retry(harness, original)
    assert response.status_code == 200 and response.json()["persisted"] is True
    assert len(harness.repo.saved) == before
    assert len(harness.graph.invocations) == 1


def test_missing_temporary_result_does_not_fall_back_to_regeneration(harness):
    original = prime_failed_save(harness)
    api.pending_runs.clear()  # Restart/expiry/eviction has the same API outcome.
    before = len(harness.repo.saved)
    response = retry(harness, original)
    assert response.status_code == 404
    assert len(harness.repo.saved) == before
    assert len(harness.graph.invocations) == 1
    assert harness.graph.snapshot_reads == []


def test_retained_result_is_not_mutated_by_old_objects_or_request_payload(harness):
    original = prime_failed_save(harness)
    frozen = deepcopy(harness.repo.saved[0])
    harness.graph.result["answer"] = "이전 객체를 나중에 변경한 값"
    harness.repo.saved[0]["answer_coverage"]["injected"] = True
    harness.repo.save_results = [True]
    response = retry(harness, original, {"expected_answer_version": original["answer_version"],
                                         "answer": "클라이언트가 덮어쓰려는 값"})
    assert response.status_code in {200, 422}
    if response.status_code == 200:
        assert harness.repo.saved[-1] == frozen
    assert len(harness.graph.invocations) == 1


def test_pending_initial_save_blocks_review_before_any_replay(harness):
    harness.graph.result = final_state("needs_review")
    original = prime_failed_save(harness)
    before = len(harness.repo.saved)
    decisions = [{"claim_id": item["id"], "label": "supported"} for item in original["verdicts"]]
    response = harness.client.post(f"/verify/{original['thread_id']}/review", json={"decisions": decisions})
    assert response.status_code == 409
    assert len(harness.repo.saved) == before
    assert len(harness.graph.invocations) == 1


@pytest.mark.parametrize("already_saved", [False, True])
def test_stale_answer_version_is_rejected_before_writing(harness, already_saved):
    original = prime_failed_save(harness)
    if already_saved:
        harness.repo.rows[original["thread_id"]] = deepcopy(harness.repo.saved[0])
    before = len(harness.repo.saved)
    response = retry(harness, original, {"expected_answer_version": answer_version("다른 답변")})
    assert response.status_code == 409
    assert len(harness.repo.saved) == before
    assert len(harness.graph.invocations) == 1


def test_existing_human_reviewed_record_is_not_replayed_or_overwritten(harness):
    thread_id = str(uuid.uuid4())
    saved = {**final_state(human_reviewed=True), "thread_id": thread_id,
             "reviews": [{"claim_id": "existing", "label": "refuted"}]}
    harness.repo.rows[thread_id] = deepcopy(saved)
    response = retry(harness, {"thread_id": thread_id}, {"expected_answer_version": answer_version(saved["answer"])})
    assert response.status_code == 200 and response.json()["persisted"] is True
    assert harness.repo.rows[thread_id] == saved
    assert harness.repo.saved == []
    assert harness.graph.invocations == []


def test_unpersisted_human_review_state_is_not_saved_without_atomic_review_log(harness):
    harness.graph.result = final_state(human_reviewed=True)
    harness.graph.result["revision_history"].append({"phase": "human_review", "review_decisions": []})
    original = prime_failed_save(harness)
    before = len(harness.repo.saved)
    response = retry(harness, original)
    assert response.status_code in {404, 409}
    assert len(harness.repo.saved) == before
    assert len(harness.graph.invocations) == 1


def test_unknown_thread_does_not_rerun_or_use_partial_checkpoint(harness):
    response = retry(harness, {"thread_id": str(uuid.uuid4())})
    assert response.status_code == 404
    assert harness.repo.saved == []
    assert harness.graph.invocations == []
    assert harness.graph.snapshot_reads == []


def test_database_read_failure_does_not_blindly_insert_or_regenerate(harness):
    original = prime_failed_save(harness)
    harness.repo.read_error = OSError("synthetic disconnected database")
    before = len(harness.repo.saved)
    response = retry(harness, original)
    assert response.status_code == 503
    assert len(harness.repo.saved) == before
    assert len(harness.graph.invocations) == 1


def test_explicitly_disabled_database_rejects_retry_without_verification(harness):
    harness.repo.enabled = False
    response = retry(harness, {"thread_id": str(uuid.uuid4())})
    assert response.status_code == 503
    assert harness.repo.saved == []
    assert harness.graph.invocations == []


def test_nonretryable_repository_diagnostic_disables_retry_offer(harness, monkeypatch):
    save = harness.repo.save_run

    def save_with_schema_failure(state):
        result = save(state)
        harness.repo.last_error = {"operation": "save_run", "kind": "schema", "retryable": False}
        return result

    monkeypatch.setattr(harness.repo, "save_run", save_with_schema_failure)
    original = prime_failed_save(harness)
    assert original["persistence"]["status"] == "failed"
    assert original["persistence"]["retryable"] is False


@pytest.mark.parametrize("version", ["short", "z" * 64, "a" * 65, 123])
def test_invalid_expected_version_rejected_without_side_effects(harness, version):
    response = retry(harness, {"thread_id": str(uuid.uuid4())}, {"expected_answer_version": version})
    assert response.status_code == 422
    assert harness.repo.saved == []
    assert harness.graph.invocations == []


def test_invalid_thread_id_rejected_without_side_effects(harness):
    response = retry(harness, {"thread_id": "not-a-uuid"})
    assert response.status_code == 422
    assert harness.repo.saved == []
    assert harness.graph.invocations == []


def test_health_distinguishes_enabled_from_observed_sql_availability(harness):
    harness.repo.availability = 'unavailable'
    degraded = harness.client.get('/health').json()
    assert degraded['sql'] is False
    assert degraded['sql_status']['enabled'] is True
    assert degraded['sql_status']['availability'] == 'unavailable'
    harness.repo.availability = 'available'
    restored = harness.client.get('/health').json()
    assert restored['sql'] is True
    assert harness.graph.invocations == []
