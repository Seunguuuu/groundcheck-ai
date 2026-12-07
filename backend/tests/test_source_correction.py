from dataclasses import replace
from types import SimpleNamespace

import app.graph as graph_module
from app.graph import VerificationGraph
from app.schemas import Evidence, ExternalEvidence
from app.services.retrieval import split_atomic_claims
from app.services.web_retrieval import expanded_retrieval_query, select_external_passage


def prediction(label):
    return {"label": label, "confidence": 0.99,
            "probabilities": {key: 0.99 if key == label else 0.005
                              for key in ("supported", "refuted", "neutral")}}


def test_korean_nouns_are_not_sentence_boundaries():
    text = "달의 바다 지역은 현무암이다. 지구보다 작은 천체이다."
    assert split_atomic_claims(text) == ["달의 바다 지역은 현무암이다.", "지구보다 작은 천체이다."]


def test_composition_query_does_not_expand_into_hangul_creation():
    query = expanded_retrieval_query("달은 치즈로 만들어졌다.")
    assert "암석" in query
    assert "훈민정음" not in query


def test_geological_paragraph_retains_subject_context():
    text = "=== 바다 ===\n이 지역은 현무암과 용암대지이기 때문에 검은색을 띤다. 이 바다는 달의 앞면 일부를 차지한다."
    item = ExternalEvidence(title="달", url="https://example.org/moon", text=text, score=0.24)
    selected = select_external_passage("달은 치즈로 만들어졌다.", item)
    assert selected is not None
    assert selected.text == text  # Original context, not a fabricated paraphrase.
    assert selected.score >= 0.18


def test_subject_title_or_heading_alone_is_not_evidence():
    for text in ["== 지형 ==", "회의에서는 금속 재료의 가격을 논의했다."]:
        item = ExternalEvidence(title="달", url="https://example.org/moon", text=text, score=1)
        assert select_external_passage("달은 치즈로 만들어졌다.", item) is None


def test_unrelated_government_snippet_is_not_rescued_by_topic_words():
    item = ExternalEvidence(title="야시장", url="https://example.org/news", source_type="government",
                            text="한 달에 매출을 올렸다. 치즈 재료로 음식을 만들어 판매한다.", score=1)
    assert select_external_passage("달은 치즈로 만들어졌다.", item) is None


def test_correction_uses_external_source_and_does_not_inherit_document_refutation(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, "settings", replace(graph_module.settings, web_validation_enabled=True))
    external = ExternalEvidence(title="달", url="https://example.org/moon",
                                text="달은 암석으로 이루어져 있다.", score=0.8)
    monkeypatch.setattr(graph_module, "search_external_sources", lambda *a, **k: SimpleNamespace(items=[external], error=None))
    monkeypatch.setattr(graph.nli, "predict", lambda *a: prediction("refuted"))
    doc = Evidence(id="uploaded", text="달은 치즈로 만들어졌다.", source="bad.txt", score=1)
    state = {"question": "달은 치즈로 만들어졌나요?", "document_name": "bad.txt", "evidence": [doc.model_dump()]}
    state.update(graph._validate_sources(state))
    assert state["evidence"] == []
    assert state["source_verdicts"][0]["label"] == "refuted"
    assert state["correction_evidence"][0]["text"] == external.text
    seen = []
    def generate(question, evidence):
        seen.extend(evidence)
        return "달은 암석으로 이루어져 있다."
    monkeypatch.setattr(graph.llm, "generate", generate)
    state.update(graph._generate(state))
    assert all(item.id != "uploaded" for item in seen)
    assert external.url in seen[0].source
    state["claims"] = [state["answer"]]
    state.update(graph._retrieve_claim_evidence(state))
    monkeypatch.setattr(graph.nli, "predict", lambda *a: prediction("supported"))
    verdict = graph._verify(state)["verdicts"][0]
    assert verdict["label"] == "supported"
    assert external.url in verdict["evidence"]["source"]
    graph.close()


def test_conflicting_external_sources_do_not_create_correction(monkeypatch):
    graph = VerificationGraph()
    monkeypatch.setattr(graph_module, "settings", replace(graph_module.settings, web_validation_enabled=True))
    sources = [ExternalEvidence(title="달", url=f"https://example.org/{i}", text=text, score=1)
               for i, text in enumerate(["달은 암석으로 이루어져 있다.", "달은 치즈 재료로 만들어졌다."])]
    monkeypatch.setattr(graph_module, "search_external_sources", lambda *a, **k: SimpleNamespace(items=sources, error=None))
    monkeypatch.setattr(graph.nli, "predict", lambda text, claim: prediction("refuted" if "암석" in text else "supported"))
    doc = Evidence(id="uploaded", text="달은 치즈로 만들어졌다.", source="bad.txt", score=1)
    result = graph._validate_sources({"evidence": [doc.model_dump()]})
    assert result["source_verdicts"][0]["label"] == "neutral"
    assert result["correction_evidence"] == []
    graph.close()
