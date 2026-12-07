"""Offline durable-job protocol tests: fake SQL/graph, zero paid API calls."""
from copy import deepcopy
from datetime import datetime, timezone
from threading import Lock
from types import SimpleNamespace
import uuid

import pytest
from fastapi.testclient import TestClient

import app.main as api
from app.schemas import VerifyRequest
from app.services.review_versions import answer_version
from app.services.verification_jobs import (
    JobConflict, JobQueueFull, VerificationJobManager, public_job,
    request_fingerprint, JOB_SCHEMA_STATEMENTS,
)


def response_for(payload, job_id):
    return {"thread_id": job_id, "question": payload["question"],
            "status": "no_claims", "answer": "합성 답변입니다.", "iteration": 0,
            "verdicts": [], "persisted": True,
            "answer_coverage": {"pipeline_version": api.PIPELINE_VERSION}}


class MemoryStore:
    """Claim semantics mirror SQL. This is a test fake, not runtime storage."""
    def __init__(self, *, limit=64):
        self.rows = {}
        self.limit = limit
        self.lock = Lock()
        self.unavailable = False
        self.finish_failures = 0
        self.finish_calls = 0
        self.expired = set()
        self.heartbeats = []

    def get(self, key):
        if self.unavailable:
            raise RuntimeError("synthetic database down")
        return deepcopy(self.rows.get(str(key)))

    def enqueue(self, key, fingerprint, payload, version):
        if self.unavailable:
            raise RuntimeError("synthetic database down")
        with self.lock:
            if key in self.rows:
                if self.rows[key]["request_fingerprint"] != fingerprint:
                    raise JobConflict("입력 충돌")
                return deepcopy(self.rows[key]), True
            if sum(row["status"] in {"queued", "running"} for row in self.rows.values()) >= self.limit:
                raise JobQueueFull("대기열 가득 참")
            self.rows[key] = {"id": key, "request_fingerprint": fingerprint,
                              "input_payload": deepcopy(payload), "pipeline_version": version,
                              "status": "queued", "created_at": "2026-11-03T00:00:00+00:00",
                              "updated_at": "2026-11-03T00:00:00+00:00", "owner_token": None}
            return deepcopy(self.rows[key]), False

    def interrupt_expired(self):
        if self.unavailable:
            raise RuntimeError("synthetic database down")
        for key in self.expired:
            if self.rows[key]["status"] == "running":
                self.rows[key].update(status="interrupted", error={"code": "worker_interrupted", "message": "중단"})

    def claim(self, version):
        if self.unavailable:
            raise RuntimeError("synthetic database down")
        with self.lock:
            for row in self.rows.values():
                if row["status"] == "queued" and row["pipeline_version"] != version:
                    row.update(status="interrupted", error={"code": "pipeline_changed", "message": "버전 변경"})
            if any(row["status"] == "running" for row in self.rows.values()):
                return None
            for row in self.rows.values():
                if row["status"] == "queued":
                    row.update(status="running", owner_token=str(uuid.uuid4()))
                    return deepcopy(row)
        return None

    def heartbeat(self, key, owner):
        self.heartbeats.append((key, owner))
        return self.rows[key]["status"] == "running" and self.rows[key]["owner_token"] == owner

    def finish(self, key, owner, *, result=None, error=None):
        self.finish_calls += 1
        if self.finish_failures:
            self.finish_failures -= 1
            raise RuntimeError("synthetic finalization outage")
        row = self.rows[key]
        if row["owner_token"] != owner or row["status"] not in {"running", "interrupted"}:
            return False
        row.update(status="succeeded" if result is not None else "failed",
                   result=deepcopy(result), error=deepcopy(error))
        return True

    def interrupt_owner(self, key, owner):
        row = self.rows[key]
        if row["owner_token"] == owner and row["status"] == "running":
            row.update(status="interrupted", error={"code": "server_stopped", "message": "중단"})
            return True
        return False

    def recover_result(self, key, version, result):
        row = self.rows[str(key)]
        if row["status"] == "interrupted" and row["pipeline_version"] == version:
            row.update(status="succeeded", result=deepcopy(result), error=None)
            return True
        return False


@pytest.fixture
def client_jobs(monkeypatch):
    """A bare client does not enter application lifespan or connect to SQL."""
    store, calls = MemoryStore(), []
    def execute(payload, key):
        calls.append((deepcopy(payload), key))
        return response_for(payload, key)
    manager = VerificationJobManager(store, execute, api.PIPELINE_VERSION)
    monkeypatch.setattr(api, "job_manager", manager)
    monkeypatch.setattr(api, "repository", SimpleNamespace(enabled=True))
    client = TestClient(api.app)
    yield SimpleNamespace(store=store, manager=manager, calls=calls, client=client)
    client.close()


def submit(h, *, key=None, body=None):
    key = key or str(uuid.uuid4())
    body = body or {"question": "합성 질문은 무엇인가요?"}
    return key, h.client.post("/verification-jobs", headers={"Idempotency-Key": key}, json=body)


def test_registration_returns_202_before_any_inference(client_jobs):
    key, response = submit(client_jobs)
    assert response.status_code == 202
    assert response.json()["job_id"] == key
    assert response.json()["status"] == "queued"
    assert response.json()["reused"] is False
    assert client_jobs.calls == []


def test_duplicate_same_key_reuses_queued_running_and_completed_job(client_jobs):
    h = client_jobs
    key, _ = submit(h)
    _, queued = submit(h, key=key)
    assert queued.json()["reused"] is True
    row = h.store.claim(api.PIPELINE_VERSION)
    _, running = submit(h, key=key)
    assert running.json()["status"] == "running"
    h.store.finish(key, row["owner_token"], result=response_for(row["input_payload"], key))
    _, finished = submit(h, key=key)
    assert finished.json()["status"] == "succeeded"
    assert finished.json()["result"]["thread_id"] == key
    assert h.calls == []


@pytest.mark.parametrize("body", [
    {"question": "다른 질문입니다"},
    {"question": "합성 질문은 무엇인가요?", "document_text": "다른 문서"},
    {"question": "합성 질문은 무엇인가요?", "document_name": "다른 이름"},
])
def test_same_key_with_changed_input_is_409_without_work(client_jobs, body):
    key, _ = submit(client_jobs)
    _, response = submit(client_jobs, key=key, body=body)
    assert response.status_code == 409
    assert client_jobs.calls == []


def test_key_is_required_and_must_be_uuid(client_jobs):
    client = client_jobs.client
    assert client.post("/verification-jobs", json={"question": "질문입니다"}).status_code == 422
    assert client.post("/verification-jobs", headers={"Idempotency-Key": "bad"}, json={"question": "질문입니다"}).status_code == 422
    assert client_jobs.calls == []


def test_invalid_payload_cannot_enqueue_or_infer(client_jobs):
    _, response = submit(client_jobs, body={"question": " "})
    assert response.status_code == 422
    assert client_jobs.store.rows == {}
    assert client_jobs.calls == []


def test_unavailable_database_rejects_registration_before_inference(client_jobs):
    client_jobs.store.unavailable = True
    _, response = submit(client_jobs)
    assert response.status_code == 503
    assert client_jobs.calls == []
    assert client_jobs.store.rows == {}


def test_disabled_repository_rejects_even_if_job_manager_exists(client_jobs):
    api.repository.enabled = False
    _, response = submit(client_jobs)
    assert response.status_code == 503
    assert client_jobs.calls == []


def test_queue_bound_rejects_new_id_but_keeps_duplicate_recovery(client_jobs):
    client_jobs.store.limit = 1
    key, _ = submit(client_jobs)
    _, full = submit(client_jobs)
    assert full.status_code == 429
    _, existing = submit(client_jobs, key=key)
    assert existing.status_code == 202 and existing.json()["reused"]
    assert client_jobs.calls == []


def test_old_synchronous_run_id_cannot_be_reused_for_new_paid_job(client_jobs):
    api.repository.get_run = lambda run_id: {"thread_id": str(run_id), "answer": "기존 기록"}
    _, response = submit(client_jobs)
    assert response.status_code == 409
    assert client_jobs.store.rows == {} and client_jobs.calls == []


def test_job_polling_never_invokes_graph(client_jobs):
    key, _ = submit(client_jobs)
    for _ in range(3):
        response = client_jobs.client.get(f"/verification-jobs/{key}")
        assert response.status_code == 200 and response.json()["status"] == "queued"
    assert client_jobs.calls == []


def test_unknown_job_is_404_without_creating_work(client_jobs):
    response = client_jobs.client.get(f"/verification-jobs/{uuid.uuid4()}")
    assert response.status_code == 404
    assert client_jobs.store.rows == {} and client_jobs.calls == []


def test_worker_executes_registered_job_once_and_stores_full_result(client_jobs):
    key, _ = submit(client_jobs)
    assert client_jobs.manager.run_once()
    response = client_jobs.client.get(f"/verification-jobs/{key}")
    assert response.json()["status"] == "succeeded"
    assert response.json()["result"]["answer"] == "합성 답변입니다."
    assert response.json()["result"]["completion_kind"]
    assert len(client_jobs.calls) == 1
    assert client_jobs.manager.run_once() is False
    _, repeated = submit(client_jobs, key=key)
    assert repeated.json()["reused"] is True and len(client_jobs.calls) == 1


def test_finalization_outage_retries_only_sql_not_inference(client_jobs):
    key, _ = submit(client_jobs)
    client_jobs.store.finish_failures = 2
    for _ in range(2):
        with pytest.raises(RuntimeError, match="finalization"):
            client_jobs.manager.run_once()
    assert len(client_jobs.calls) == 1
    assert client_jobs.manager.run_once()
    assert client_jobs.store.rows[key]["status"] == "succeeded"
    assert len(client_jobs.calls) == 1


def test_provider_failure_is_terminal_and_not_automatically_retried(client_jobs):
    key, _ = submit(client_jobs)
    client_jobs.manager.execute = lambda *_: (_ for _ in ()).throw(RuntimeError("synthetic failure"))
    client_jobs.manager.safe_error = lambda error: "공개용 오류"
    assert client_jobs.manager.run_once()
    result = client_jobs.client.get(f"/verification-jobs/{key}").json()
    assert result["status"] == "failed"
    assert result["error"] == {"code": "verification_failed", "message": "공개용 오류"}
    _, response = submit(client_jobs, key=key)
    assert response.json()["status"] == "failed"
    assert client_jobs.manager.run_once() is False


def test_restart_and_expired_lease_never_redispatches_interrupted_job(client_jobs):
    key, _ = submit(client_jobs)
    row = client_jobs.store.claim(api.PIPELINE_VERSION)
    client_jobs.store.expired.add(key)
    restarted = VerificationJobManager(client_jobs.store, client_jobs.manager.execute, api.PIPELINE_VERSION)
    assert restarted.run_once() is False
    assert client_jobs.store.rows[key]["status"] == "interrupted"
    assert client_jobs.calls == []
    # A late original owner can still persist its already-computed result.
    assert client_jobs.store.finish(key, row["owner_token"], result=response_for(row["input_payload"], key))
    assert restarted.run_once() is False and client_jobs.calls == []


def test_old_version_queued_job_is_interrupted_not_run_under_new_code(client_jobs):
    key, _ = submit(client_jobs)
    manager = VerificationJobManager(client_jobs.store, client_jobs.manager.execute, "different-code")
    assert manager.run_once() is False
    assert client_jobs.store.rows[key]["status"] == "interrupted"
    assert client_jobs.calls == []


def test_snapshot_survives_disappearance_of_uploaded_document(client_jobs, monkeypatch):
    document_id = str(uuid.uuid4())
    monkeypatch.setitem(api.documents, document_id, {"name": "문서", "text": "원본 문서"})
    body = {"question": "문서 내용은 무엇인가요?", "document_id": document_id}
    key, response = submit(client_jobs, body=body)
    assert response.status_code == 202
    del api.documents[document_id]
    _, reused = submit(client_jobs, key=key, body=body)
    assert reused.status_code == 202 and reused.json()["reused"] is True
    client_jobs.manager.run_once()
    assert client_jobs.calls[0][0]["document_text"] == "원본 문서"


def test_unknown_document_cannot_create_job(client_jobs):
    _, response = submit(client_jobs, body={"question": "문서 질문", "document_id": "missing"})
    assert response.status_code == 404
    assert client_jobs.store.rows == {} and client_jobs.calls == []


def test_two_managers_cannot_claim_same_or_parallel_live_job(client_jobs):
    submit(client_jobs)
    submit(client_jobs)
    first = client_jobs.store.claim(api.PIPELINE_VERSION)
    assert first is not None
    assert client_jobs.store.claim(api.PIPELINE_VERSION) is None


def test_public_projection_hides_stored_document_owner_and_hash():
    source = {"id": uuid.uuid4(), "status": "succeeded", "pipeline_version": "fixture",
              "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc),
              "input_payload": {"document_text": "private"}, "request_fingerprint": "hidden",
              "owner_token": "hidden", "lease_expires_at": "hidden", "result": {"answer": "shown"}}
    result = public_job(source)
    assert set(result) == {"job_id", "status", "pipeline_version", "created_at", "updated_at", "reused", "result"}
    result["result"]["answer"] = "changed"
    assert source["result"]["answer"] == "shown"


def test_request_fingerprint_is_order_independent_and_input_sensitive():
    assert request_fingerprint({"a": 1, "b": 2}) == request_fingerprint({"b": 2, "a": 1})
    assert request_fingerprint({"question": "가"}) != request_fingerprint({"question": "나"})
    with pytest.raises(ValueError):
        request_fingerprint({"n": float("nan")})


def test_schema_encodes_terminal_result_and_unique_id_invariants():
    schema = "\n".join(JOB_SCHEMA_STATEMENTS)
    assert "id UUID PRIMARY KEY" in schema
    assert "CHECK ((status = 'succeeded') = (result IS NOT NULL))" in schema
    assert "request_fingerprint" in schema
    assert "lease_expires_at" in schema


def test_interrupted_job_recovers_already_saved_matching_result_without_model(client_jobs):
    h = client_jobs
    key, _ = submit(h)
    row = h.store.claim(api.PIPELINE_VERSION)
    h.store.expired.add(key)
    saved = response_for(row["input_payload"], key)
    saved["source_verdicts"] = []
    api.repository.get_run = lambda run_id: deepcopy(saved)
    response = h.client.get(f"/verification-jobs/{key}")
    assert response.status_code == 200
    assert response.json()["status"] == "succeeded"
    assert "복구" in response.json()["result"]["engine"]
    assert h.calls == []
    assert h.manager.run_once() is False


def test_interrupted_job_recovers_actual_repository_id_uuid_shape_without_model(client_jobs):
    h = client_jobs
    key, _ = submit(h)
    row = h.store.claim(api.PIPELINE_VERSION)
    h.store.expired.add(key)
    saved = response_for(row["input_payload"], key)
    saved["id"] = uuid.UUID(saved.pop("thread_id"))
    saved["source_verdicts"] = []
    saved["created_at"] = datetime.now(timezone.utc)
    api.repository.get_run = lambda run_id: deepcopy(saved)
    response = h.client.get(f"/verification-jobs/{key}")
    assert response.status_code == 200 and response.json()["status"] == "succeeded"
    assert response.json()["result"]["thread_id"] == key
    assert h.calls == []


@pytest.mark.parametrize("identity_case", ["conflicting", "missing", "invalid"])
def test_interrupted_job_does_not_recover_missing_invalid_or_conflicting_ids(client_jobs, identity_case):
    h = client_jobs
    key, _ = submit(h)
    row = h.store.claim(api.PIPELINE_VERSION)
    h.store.expired.add(key)
    saved = response_for(row["input_payload"], key)
    saved["source_verdicts"] = []
    if identity_case == "conflicting":
        saved["id"] = uuid.uuid4()
    elif identity_case == "missing":
        del saved["thread_id"]
    else:
        saved["id"] = "not-a-uuid"
    api.repository.get_run = lambda run_id: deepcopy(saved)
    response = h.client.get(f"/verification-jobs/{key}")
    assert response.status_code == 200 and response.json()["status"] == "interrupted"
    assert h.calls == []


@pytest.mark.parametrize("difference", ["question", "pipeline_version", "missing", "unfinished", "run_id"])
def test_interrupted_job_recovery_rejects_unrelated_or_unfinished_saved_result(client_jobs, difference):
    h = client_jobs
    key, _ = submit(h)
    row = h.store.claim(api.PIPELINE_VERSION)
    h.store.expired.add(key)
    saved = response_for(row["input_payload"], key)
    saved["source_verdicts"] = []
    if difference == "question":
        saved["question"] = "다른 질문"
    elif difference == "pipeline_version":
        saved["answer_coverage"]["pipeline_version"] = "wrong-code"
    elif difference == "unfinished":
        saved["status"] = "running"
    elif difference == "run_id":
        saved["thread_id"] = str(uuid.uuid4())
    else:
        saved = None
    api.repository.get_run = lambda run_id: deepcopy(saved)
    response = h.client.get(f"/verification-jobs/{key}")
    assert response.status_code == 200 and response.json()["status"] == "interrupted"
    assert h.calls == []


def test_stop_before_dispatch_interrupts_claim_without_inference(client_jobs):
    key, _ = submit(client_jobs)
    client_jobs.manager.stop()
    assert client_jobs.manager.run_once() is False
    assert client_jobs.store.rows[key]["status"] == "interrupted"
    assert client_jobs.calls == []


def test_history_storage_retries_from_durable_job_after_ram_loss_without_inference(client_jobs):
    h = client_jobs
    key, _ = submit(h)
    h.manager.run_once()
    calls_before = deepcopy(h.calls)
    saved = []
    api.repository.get_run = lambda _: None
    api.repository.save_run = lambda state: saved.append(deepcopy(state)) or True
    api.pending_runs.clear()
    response = h.client.post(f"/verify/{key}/persist", json={})
    assert response.status_code == 200 and response.json()["persisted"] is True
    assert saved[0]["answer"] == h.store.rows[key]["result"]["answer"]
    assert saved[0]["thread_id"] == key
    assert h.calls == calls_before


def test_durable_job_storage_retry_checks_expected_answer_version(client_jobs):
    h = client_jobs
    key, _ = submit(h)
    h.manager.run_once()
    api.repository.get_run = lambda _: None
    saved = []
    api.repository.save_run = lambda state: saved.append(state) or True
    api.pending_runs.clear()
    response = h.client.post(f"/verify/{key}/persist", json={"expected_answer_version": "0" * 64})
    assert response.status_code == 409 and saved == []
    assert len(h.calls) == 1


@pytest.mark.parametrize("field", ["thread_id", "question", "pipeline_version"])
def test_durable_job_storage_retry_rejects_mismatched_original_result(client_jobs, field):
    h = client_jobs
    key, _ = submit(h)
    h.manager.run_once()
    api.repository.get_run = lambda _: None
    result = h.store.rows[key]["result"]
    if field == "pipeline_version":
        result["answer_coverage"]["pipeline_version"] = "wrong"
    else:
        result[field] = "wrong"
    saved = []
    api.repository.save_run = lambda state: saved.append(state) or True
    api.pending_runs.clear()
    response = h.client.post(f"/verify/{key}/persist", json={})
    assert response.status_code == 409 and saved == []
    assert len(h.calls) == 1


def test_durable_job_failed_history_retry_reports_durable_retention(client_jobs):
    h = client_jobs
    key, _ = submit(h)
    h.manager.run_once()
    api.repository.get_run = lambda _: None
    api.repository.save_run = lambda state: False
    api.repository.status = lambda: {"enabled": True, "last_error": {"retryable": True}}
    api.pending_runs.clear()
    response = h.client.post(f"/verify/{key}/persist", json={})
    assert response.status_code == 200 and response.json()["persisted"] is False
    meta = response.json()["persistence"]
    assert meta["retryable"] is True and "작업 DB" in meta["message"]
    assert "임시 보관은 서버 재시작" not in meta["message"]
    assert len(h.calls) == 1
