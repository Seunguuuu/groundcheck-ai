import os
import uuid

import pytest
from fastapi.testclient import TestClient

import app.main as api
from app.repository import Repository


@pytest.fixture
def client(monkeypatch):
    repo = Repository()
    repo.enabled = False
    monkeypatch.setattr(repo, "initialize", lambda: None)
    monkeypatch.setattr(api, "repository", repo)
    with TestClient(api.app) as client:
        yield client


def test_records_db_failure_is_not_empty_success(client):
    for url in ["/history", f"/history/{uuid.uuid4()}", "/reports"]:
        response = client.get(url)
        assert response.status_code == 503
        assert "DB" in response.json()["detail"]


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "status=wrong", "q=" + "a" * 201])
def test_history_invalid_filters(client, query):
    assert client.get("/history?" + query).status_code == 422


@pytest.mark.parametrize("query", ["days=0", "days=-1", "days=3651", "days=abc"])
def test_report_invalid_period(client, query):
    assert client.get("/reports?" + query).status_code == 422


def test_detail_id_and_missing_record(client, monkeypatch):
    assert client.get("/history/not-a-uuid").status_code == 422
    monkeypatch.setattr(api.repository, "get_run", lambda _: None)
    assert client.get(f"/history/{uuid.uuid4()}").status_code == 404


def test_history_filters_forwarded(client, monkeypatch):
    seen = {}
    def listing(**kwargs):
        seen.update(kwargs)
        return {"items": [], "total": 0, "limit": kwargs["limit"], "offset": kwargs["offset"]}
    monkeypatch.setattr(api.repository, "list_runs", listing)
    response = client.get("/history", params={"q": "  ' OR 1=1 --  ", "status": "completed", "limit": 5, "offset": 10})
    assert response.status_code == 200
    assert response.json()["total"] == 0
    assert seen == {"query": "' OR 1=1 --", "status": "completed", "limit": 5, "offset": 10}


@pytest.mark.skipif(os.getenv("TEST_DATABASE") != "1", reason="Requires explicit local PostgreSQL test opt-in")
def test_records_real_sql(monkeypatch):
    repo = Repository()
    repo.initialize()
    assert repo.enabled
    monkeypatch.setattr(api, "repository", repo)
    run_id, claim_id, source_id = [str(uuid.uuid4()) for _ in range(3)]
    question = f"[기록 집계 테스트] {run_id} %_ ' OR 1=1 --"
    state = {"thread_id": run_id, "question": question, "answer": "테스트 답변", "iteration": 1,
             "status": "completed", "verdicts": [{"id": claim_id, "claim": "테스트 주장", "label": "supported",
             "confidence": 0.9, "probabilities": {"supported": 0.9}, "explanation": "보존할 판정 설명",
             "human_reviewed": True, "evidence": {"text": "테스트 근거", "source": "test"}}],
             "source_verdicts": [{"id": source_id, "evidence_id": str(uuid.uuid4()), "claim": "문서 주장",
             "label": "neutral", "confidence": 0.6, "probabilities": {"neutral": 0.6},
             "explanation": "외부 근거 부족", "search_status": "no_results"}]}
    before = repo.get_report()
    state.update(initial_answer="최초 생성 답변", stop_reason="자동 검증 완료",
                 revision_history=[{"iteration": 0, "answer": "최초 생성 답변", "verdicts": [],
                     "decision": {"action": "human_review", "reasons": ["질문 일부 누락"], "evidence_ids": ["direct"]}}],
                 answer_coverage={"status": "partial", "issues": ["질문 일부 누락"],
                     "retrieval": [{"query": "테스트 구성 성분", "status": "ready", "selected": 1,
                        "rejected": [{"title": "검색 요약", "url": "https://example.org", "reason": "본문 아님"}]}]},
                 question_evidence=[{"id": "direct", "text": "직접 근거 원문", "source": "https://example.org", "score": 1}])
    try:
        assert repo.save_run(state)
        assert repo.save_reviews(run_id, [{"claim_id": claim_id, "label": "supported", "comment": "검토 의견"}])
        with TestClient(api.app) as client:
            listing = client.get("/history", params={"q": question, "limit": 1}).json()
            assert listing["total"] == 1
            assert listing["items"][0]["claim_count"] == 1
            assert listing["items"][0]["source_count"] == 1
            assert listing["items"][0]["review_count"] == 1
            assert client.get("/history", params={"q": question, "offset": 1}).json()["items"] == []
            assert client.get("/history", params={"q": question, "status": "needs_review"}).json()["total"] == 0
            # SQL metacharacters must be a literal substring, not wildcard/injection.
            assert client.get("/history", params={"q": run_id + " %_ ' OR 1=1 --"}).json()["total"] == 1
            detail = client.get(f"/history/{run_id}").json()
            assert detail["answer"] == "테스트 답변"
            assert detail["initial_answer"] == "최초 생성 답변"
            assert detail["revision_history"][0]["iteration"] == 0
            assert detail["revision_history"] == state["revision_history"]
            assert detail["stop_reason"] == "자동 검증 완료"
            assert detail["answer_coverage"] == state["answer_coverage"]
            assert detail["question_evidence"] == state["question_evidence"]
            assert detail["verdicts"][0]["explanation"] == "보존할 판정 설명"
            assert detail["verdicts"][0]["human_reviewed"] is True
            assert detail["source_verdicts"][0]["search_status"] == "no_results"
            assert detail["reviews"][0]["comment"] == "검토 의견"
            report = client.get("/reports").json()
            assert report["total_runs"] == before["total_runs"] + 1
            assert report["completed"] == before["completed"] + 1
            assert report["reviewed_runs"] == before["reviewed_runs"] + 1
            assert report["answer_labels"]["supported"] == before["answer_labels"]["supported"] + 1
            assert report["document_labels"]["neutral"] == before["document_labels"]["neutral"] + 1
            assert report["review_labels"]["supported"] == before["review_labels"]["supported"] + 1
            assert client.get("/reports?days=7").status_code == 200
    finally:
        # Remove only this test's UUID, never existing user records.
        with repo._connect() as conn:
            conn.execute("DELETE FROM verification_runs WHERE id=%s", (run_id,))


def test_empty_report_with_real_sql(monkeypatch):
    """Exercise the aggregate against empty TEMP tables, without touching real rows."""
    if os.getenv("TEST_DATABASE") != "1":
        pytest.skip("Requires explicit local PostgreSQL test opt-in")
    repo = Repository()
    original_connect = repo._connect
    def connect_empty():
        conn = original_connect()
        conn.autocommit = True
        for table in ["verification_runs", "claim_verdicts", "source_verdicts", "human_reviews"]:
            conn.execute(f"CREATE TEMP TABLE {table} (LIKE public.{table})")
        conn.autocommit = False
        return conn
    monkeypatch.setattr(repo, "_connect", connect_empty)
    report = repo.get_report()
    assert report["total_runs"] == report["reviewed_runs"] == 0
    assert report["average_iterations"] == 0
    assert report["answer_labels"] == report["document_labels"] == report["review_labels"] == {"supported": 0, "refuted": 0, "neutral": 0}
    assert repo.list_runs()["total"] == 0
