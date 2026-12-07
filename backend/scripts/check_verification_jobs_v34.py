"""Real PostgreSQL synthetic QA, only in the isolated v34_synthetic_qa DB.

Run with --network none/shared-container network and no provider credentials.
No graph, LLM, search, public HTTP or production data is accessed.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from urllib.parse import urlsplit
import uuid

import psycopg

from app.services.verification_jobs import (
    JobConflict, JobQueueFull, VerificationJobManager, VerificationJobStore,
    public_job, request_fingerprint,
)


def main():
    url = os.environ["DATABASE_URL"]
    parsed = urlsplit(url)
    if parsed.path != "/v34_synthetic_qa" or parsed.hostname not in {"127.0.0.1", "localhost"}:
        raise RuntimeError("Only the isolated loopback v34_synthetic_qa database is allowed")
    if any(os.environ.get(name) for name in ("GEMINI_API_KEY", "OPENAI_API_KEY", "TAVILY_API_KEY")):
        raise RuntimeError("Provider credentials must be absent")

    def connect():
        return psycopg.connect(url, connect_timeout=5,
            options="-c statement_timeout=5000 -c lock_timeout=3000")

    version = "synthetic-v34-no-models"
    store = VerificationJobStore(connect, max_pending=64, lease_seconds=90)
    store.initialize()
    with connect() as connection:
        assert connection.execute("SELECT count(*) FROM verification_jobs_v34").fetchone()[0] == 0, "Use a fresh QA database"
    passed = []
    payload = {"question": "합성 검증 질문", "document_text": "합성 참고 문서", "document_name": "QA"}
    fingerprint = request_fingerprint(payload)
    first_id = str(uuid.uuid4())
    first, reused = store.enqueue(first_id, fingerprint, payload, version)
    assert not reused and first["status"] == "queued"
    same, reused = VerificationJobStore(connect).enqueue(first_id, fingerprint, payload, version)
    assert reused and str(same["id"]) == first_id
    try:
        store.enqueue(first_id, "a" * 64, {**payload, "question": "다른 질문"}, version)
    except JobConflict:
        pass
    else:
        raise AssertionError("Different input reused the same ID")
    passed.append("durable-register-reuse-conflict")

    def enqueue_same(_):
        return VerificationJobStore(connect).enqueue(first_id, fingerprint, payload, version)[1]
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert all(pool.map(enqueue_same, range(6)))
    passed.append("concurrent-idempotent-enqueue")

    second_id = str(uuid.uuid4())
    store.enqueue(second_id, fingerprint, payload, version)
    claimed = store.claim(version)
    assert str(claimed["id"]) == first_id
    assert VerificationJobStore(connect).claim(version) is None
    assert not store.heartbeat(first_id, str(uuid.uuid4()))
    assert not store.finish(first_id, str(uuid.uuid4()), result={"thread_id": first_id})
    assert store.heartbeat(first_id, claimed["owner_token"])
    assert store.finish(first_id, claimed["owner_token"], result={"thread_id": first_id, "answer": "합성 완료"})
    assert not store.finish(first_id, claimed["owner_token"], result={"answer": "덮어쓰기 금지"})
    assert store.get(first_id)["result"]["answer"] == "합성 완료"
    passed.append("global-claim-owner-heartbeat-terminal-immutability")

    old_id = str(uuid.uuid4())
    store.enqueue(old_id, fingerprint, payload, "old-synthetic-version")
    second = store.claim(version)
    assert str(second["id"]) == second_id
    assert store.get(old_id)["status"] == "interrupted"
    with connect() as connection:
        connection.execute("UPDATE verification_jobs_v34 SET lease_expires_at=NOW()-INTERVAL '1 second' WHERE id=%s", (second_id,))
    assert store.interrupt_expired() == 1
    assert store.get(second_id)["status"] == "interrupted"
    assert store.claim(version) is None
    assert store.finish(second_id, second["owner_token"], result={"thread_id": second_id, "answer": "같은 소유자의 늦은 결과"})
    passed.append("version-mismatch-expired-lease-no-requeue-late-result")

    third_id = str(uuid.uuid4())
    store.enqueue(third_id, fingerprint, payload, version)
    executed = []

    class LostCommitAck:
        def __init__(self, delegate):
            self.delegate = delegate
            self.lost = False

        def __getattr__(self, name):
            return getattr(self.delegate, name)

        def finish(self, *args, **kwargs):
            result = self.delegate.finish(*args, **kwargs)
            if not self.lost:
                self.lost = True
                raise psycopg.OperationalError("Synthetic finalization response loss")
            return result

    def execute(snapshot, job_id):
        executed.append(job_id)
        assert snapshot == payload
        return {"thread_id": job_id, "answer": "합성 결과, 실제 모델 미호출"}

    manager = VerificationJobManager(LostCommitAck(store), execute, version)
    try:
        manager.run_once()
    except psycopg.OperationalError:
        pass
    else:
        raise AssertionError("Synthetic ACK loss not injected")
    manager.run_once()
    assert executed == [third_id]
    assert VerificationJobStore(connect).get(third_id)["status"] == "succeeded"
    passed.append("finalization-commit-ack-loss-storage-only-retry")

    limited = VerificationJobStore(connect, max_pending=1)
    last_id = str(uuid.uuid4())
    limited.enqueue(last_id, fingerprint, payload, version)
    assert limited.enqueue(last_id, fingerprint, payload, version)[1]
    try:
        limited.enqueue(str(uuid.uuid4()), fingerprint, payload, version)
    except JobQueueFull:
        pass
    else:
        raise AssertionError("Queue limit ignored")
    passed.append("bounded-queue-reuse-even-when-full")

    public = public_job(store.get(third_id))
    assert not {"input_payload", "owner_token", "request_fingerprint", "lease_expires_at"}.intersection(public)
    copied = deepcopy(public)
    copied["result"]["answer"] = "클라이언트 변경"
    assert store.get(third_id)["result"]["answer"] != copied["result"]["answer"]
    passed.append("public-metadata-and-persisted-result-isolation")

    # Exercise the real run repository plus API handlers without entering a
    # server lifespan or constructing any provider/model client.
    import app.main as api
    from app.schemas import PersistRequest, VerifyRequest
    assert api.repository.initialize()
    graph_calls = []

    class SyntheticGraph:
        def invoke(self, snapshot):
            graph_calls.append(deepcopy(snapshot))
            return {"question": snapshot["question"], "answer": "합성 답변 · 실제 모델 미사용",
                "status": "no_claims", "iteration": 0, "verdicts": [], "source_verdicts": [],
                "answer_coverage": {"pipeline_version": api.PIPELINE_VERSION, "status": "abstained"}}

    api.verification_graph = SyntheticGraph()
    api.job_manager = VerificationJobManager(store, api._run_verification, api.PIPELINE_VERSION)
    # claim() interrupts the remaining old-version QA queue row, without inference.
    api_key = uuid.uuid4()
    body = VerifyRequest(question="합성 API 질문입니다.")
    accepted = api.submit_verification_job(body, api_key)
    assert accepted["status"] == "queued"
    row = store.claim(api.PIPELINE_VERSION)
    assert str(row["id"]) == str(api_key)
    initial = api._run_verification(row["input_payload"], str(api_key))
    assert initial.persisted
    assert store.interrupt_owner(api_key, row["owner_token"])
    api.pending_runs.clear()
    restored = api.verification_job_status(api_key)
    assert restored["status"] == "succeeded"
    assert restored["result"]["answer"] == initial.answer
    assert len(graph_calls) == 1
    passed.append("real-api-history-saved-job-finalization-lost-recovery")

    second_key = uuid.uuid4()
    api.submit_verification_job(body, second_key)
    real_save = api.repository.save_run
    api.repository.save_run = lambda _: False
    try:
        api.job_manager.run_once()
    finally:
        api.repository.save_run = real_save
    assert store.get(second_key)["status"] == "succeeded"
    assert store.get(second_key)["result"]["persisted"] is False
    assert api.repository.get_run(second_key) is None
    api.pending_runs.clear()
    persisted = api.persist_result(second_key, PersistRequest())
    assert persisted["persisted"]
    assert api.repository.get_run(second_key)["answer"] == initial.answer
    assert len(graph_calls) == 2
    passed.append("real-api-job-result-saved-history-lost-recovery-after-ram-clear")

    print(json.dumps({"passed": True, "scenarios": passed, "scenario_count": len(passed),
        "synthetic_execute_calls": len(executed), "synthetic_graph_calls": len(graph_calls), "paid_api_calls": 0,
        "database": "v34_synthetic_qa", "production_rows_changed": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
