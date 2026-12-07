import io
import os
import uuid
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

import app.main as api
import app.graph as graph_module
from app.graph import VerificationGraph
from app.repository import Repository
from app.schemas import Evidence, ExternalEvidence


def prediction(label="neutral"):
    return {"label": label, "confidence": 0.99,
            "probabilities": {key: 0.99 if key == label else 0.005
                              for key in ("supported", "refuted", "neutral")}}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api.repository, "initialize", lambda: None)
    monkeypatch.setattr(api.repository, "enabled", False)
    with TestClient(api.app) as client:
        yield client
    api.documents.clear()


def test_upload_text_and_invalid_files(client):
    response = client.post("/documents", files={"file": ("sample.txt", "달은 자연위성이다.".encode())})
    assert response.status_code == 200
    assert response.json()["text"] == "달은 자연위성이다."
    assert client.post("/documents", files={"file": ("a.exe", b"no")}).status_code == 415
    assert client.post("/documents", files={"file": ("a.txt", b" ")}).status_code == 422
    assert client.post("/documents", files={"file": ("a.pdf", b"broken")}).status_code == 422
    assert client.post("/documents", files={"file": ("a.txt", b"x" * 10_000_001)}).status_code == 413


def test_scanned_pdf_explains_ocr(client):
    stream = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(stream)
    response = client.post("/documents", files={"file": ("scan.pdf", stream.getvalue())})
    assert response.status_code == 422
    assert "OCR" in response.json()["detail"]


def test_pdf_text_extraction(client):
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 720 Td (The Moon is a natural satellite.) Tj ET")
    page[NameObject("/Contents")] = content
    stream = io.BytesIO()
    writer.write(stream)
    response = client.post("/documents", files={"file": ("moon.pdf", stream.getvalue())})
    assert response.status_code == 200
    assert "Moon is a natural satellite" in response.json()["text"]


def test_upload_verify_review_resume(client, monkeypatch):
    monkeypatch.setattr(api.verification_graph.nli, "predict", lambda *args: prediction())
    uploaded = client.post("/documents", files={"file": ("sample.txt", "달은 지구의 자연위성이다.".encode())}).json()
    response = client.post("/verify", json={"question": "달은 무엇인가요?", "document_id": uploaded["id"]})
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "needs_review"
    assert data["persisted"] is False
    # Unknown relation must preserve the initial answer, not rewrite it.
    assert data["iteration"] == 0
    assert data["initial_answer"]
    assert len(data["revision_history"]) == 1
    assert data["revision_history"][0]["answer"] == data["initial_answer"]
    assert data["stop_reason"]
    url = f'/verify/{data["thread_id"]}/review'
    assert client.post(url, json={"decisions": []}).status_code == 422
    assert client.post(url, json={"decisions": [{"claim_id": "wrong", "label": "supported"}]}).status_code == 409
    decisions = [{"claim_id": item["id"], "label": "supported"} for item in data["verdicts"]]
    assert client.post(url, json={"decisions": decisions + decisions}).status_code == 409
    reviewed = client.post(url, json={"decisions": decisions})
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "completed"
    assert reviewed.json()["initial_answer"] == data["initial_answer"]
    assert reviewed.json()["revision_history"][:-1] == data["revision_history"]
    assert reviewed.json()["revision_history"][-1]['phase'] == 'human_review'
    assert all(item["human_reviewed"] for item in reviewed.json()["verdicts"])
    assert client.post(url, json={"decisions": decisions}).status_code == 409


def test_unknown_session_and_provider_error(client, monkeypatch):
    response = client.post(f"/verify/{uuid.uuid4()}/review", json={"decisions": [{"claim_id": "unknown", "label": "neutral"}]})
    assert response.status_code == 404
    def fail(*args):
        raise RuntimeError("503 provider unavailable")
    monkeypatch.setattr(api.verification_graph.llm, "generate", fail)
    response = client.post("/verify", json={"question": "달은 무엇인가요?", "document_text": "달은 자연위성이다."})
    assert response.status_code == 502
    assert "503" in response.json()["detail"]


def test_rejected_document_is_removed(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, "settings", replace(graph_module.settings, web_validation_enabled=True))
    external = ExternalEvidence(title="test", url="https://example.org", text="달은 암석 천체이다.", score=1)
    monkeypatch.setattr(graph_module, "search_external_sources", lambda *args, **kwargs: SimpleNamespace(items=[external], error=None))
    monkeypatch.setattr(graph.nli, "predict", lambda *args: prediction("refuted"))
    evidence = Evidence(id=str(uuid.uuid4()), text="달은 치즈로 만들어졌다.", source="test", score=1)
    result = graph._validate_sources({"evidence": [evidence.model_dump()]})
    assert result["evidence"] == []
    assert result["source_verdicts"][0]["label"] == "refuted"
    graph.close()


def test_unverified_source_downgrades_matching_answer(monkeypatch):
    graph = VerificationGraph()
    claim = "달은 치즈로 만들어졌다."
    evidence = Evidence(id=str(uuid.uuid4()), text=claim, source="test", score=1)
    monkeypatch.setattr(graph.nli, "predict", lambda *args: prediction("supported"))
    result = graph._verify({"claims": [claim], "claim_evidence": {claim: [evidence.model_dump()]},
                           "source_verdicts": [{"claim": claim, **prediction("neutral")}]})
    assert result["verdicts"][0]["label"] == "neutral"
    graph.close()


def test_unrelated_government_snippet_cannot_reject_moon(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, "settings", replace(graph_module.settings, web_validation_enabled=True))
    unrelated = ExternalEvidence(title="별 헤는 밤", url="https://example.org/government",
                                 text="지구의 코코몽과 토성의 위성 타이탄에 사는 해리가 친구가 된다.",
                                 source_type="government", score=0.1)
    relevant = ExternalEvidence(title="달", url="https://example.org/moon",
                                text="달은 지구의 유일한 자연위성이다. 달의 지름은 약 3476km이다.", score=0.12)
    monkeypatch.setattr(graph_module, "search_external_sources", lambda *a, **k: SimpleNamespace(items=[unrelated, relevant], error=None))
    seen = []
    def predict(premise, hypothesis):
        seen.append(premise)
        return prediction("supported" if "자연위성" in premise else "refuted")
    monkeypatch.setattr(graph.nli, "predict", predict)
    evidence = Evidence(id=str(uuid.uuid4()), text="달은 지구의 자연위성이다.", source="test", score=1)
    result = graph._validate_sources({"evidence": [evidence.model_dump()]})
    assert result["source_verdicts"][0]["label"] == "supported"
    assert len(result["evidence"]) == 1
    assert len(seen) == 1
    assert seen[0] == "달은 지구의 유일한 자연위성이다."
    graph.close()


def test_empty_extraction_is_repaired_without_erasing_answer(client, monkeypatch):
    monkeypatch.setattr(api.verification_graph.llm, "decompose", lambda answer: [])
    response = client.post("/verify", json={"question": "달은 무엇인가요?", "document_text": "달은 자연위성이다."})
    result = response.json()
    assert result["status"] == "needs_review"
    assert result["verdicts"]  # The original factual answer still gets checked.
    assert result["answer_coverage"]["claim_coverage"]["complete"]


def test_repository_failure_is_reported(monkeypatch):
    repo = Repository()
    def fail():
        raise OSError("offline")
    monkeypatch.setattr(repo, "_connect", fail)
    assert repo.save_run({'thread_id':str(uuid.uuid4()), 'question':'test', 'answer':'test'}) is False
    assert repo.enabled is True  # One failure must not latch SQL off forever.
    assert repo.status()['availability'] == 'unavailable'
    assert repo.save_reviews("id", []) is False


@pytest.mark.skipif(os.getenv("TEST_DATABASE") != "1", reason="Requires explicit local PostgreSQL test opt-in")
def test_postgres_api_roundtrip(monkeypatch):
    repo = Repository()
    monkeypatch.setattr(api, "repository", repo)
    with TestClient(api.app) as client:
        assert repo.enabled
        monkeypatch.setattr(api.verification_graph.nli, "predict", lambda *args: prediction())
        response = client.post("/verify", json={"question": "[자동테스트] 달은 무엇인가요?", "document_text": "달은 지구의 자연위성이다."})
        assert response.status_code == 200
        data = response.json()
        assert data["persisted"]
        decisions = [{"claim_id": item["id"], "label": "neutral", "comment": "자동 회귀 테스트"} for item in data["verdicts"]]
        reviewed = client.post(f'/verify/{data["thread_id"]}/review', json={"decisions": decisions})
        assert reviewed.status_code == 200
        assert reviewed.json()["persisted"]
        with repo._connect() as conn:
            status = conn.execute("SELECT status FROM verification_runs WHERE id=%s", (data["thread_id"],)).fetchone()
            reviews = conn.execute("SELECT count(*) FROM human_reviews WHERE run_id=%s", (data["thread_id"],)).fetchone()
            assert status[0] == "completed"
            assert reviews[0] == len(decisions)
