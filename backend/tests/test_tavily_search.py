"""No network or billable requests. Fixture body != search snippet != AI answer."""
from dataclasses import replace
import json
from urllib.error import HTTPError

import pytest
import app.services.tavily_search as module
from app.services.question_coverage import question_requirements
from app.services.reference_sources import contains_subject, claim_subject


@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(module, "settings", replace(module.settings, tavily_api_key="fixture-secret",
        tavily_enabled=True, tavily_max_pages=3))
    module.reset_provider_state()
    monkeypatch.setattr(module.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 443))])
    yield
    module.reset_provider_state()


@pytest.mark.parametrize("url", ["http://www.nasa.gov/a", "https://user:secret@nasa.gov/a",
    "https://nasa.gov:8080/a", "https://127.0.0.1/a", "https://localhost/a",
    "https://nasa.gov./a", "https://[::1]/a", "file:///etc/passwd", "https://nasa.gov:bad/a",
    "https://service.internal/a", "https://example.com/login", "https://example.com/a?token=secret"])
def test_reject_untrusted_urls(url):
    assert module.classify_url(url) is None


@pytest.mark.parametrize("url,kind", [("https://science.nasa.gov/moon/", "government"),
    ("https://www.nato.int/a", "government"), ("https://www.yna.co.kr/a", "news"),
    ("https://pubmed.ncbi.nlm.nih.gov/1", "academic"),
    ("https://ko.wikipedia.org/wiki/test", "encyclopedia")])
def test_classify_allowed_sources(url, kind):
    assert module.classify_url(url)[1] == kind


def test_missing_key_makes_no_requests(monkeypatch):
    monkeypatch.setattr(module, "settings", replace(module.settings, tavily_api_key=None))
    monkeypatch.setattr(module, "_post", lambda *a: pytest.fail("must not spend quota"))
    assert module.search_tavily("달").diagnostics["status"] == "not_configured"


def test_search_then_extract_only_allowlisted_original_body_and_cache(monkeypatch):
    calls = []
    body = "호주의 수도는 캔버라이다. " + "호주에 대한 공식 기관의 원문 설명이며 실제로 추출한 본문이다. " * 3
    def post(endpoint, payload):
        calls.append((endpoint, payload))
        if endpoint == "search":
            assert payload["include_answer"] is False
            assert "include_domains" not in payload and "exclude_domains" not in payload
            return {"answer": "WRONG_AI", "results": [
                {"url": "https://evil.org/a", "title": "evil", "content": "WRONG_SNIPPET"},
                {"url": "https://www.dfat.gov.au/a", "title": "Australia", "content": "WRONG_SNIPPET", "score": .9}],
                "usage": {"credits": 1}}
        assert payload["urls"] == ["https://www.dfat.gov.au/a"]
        return {"results": [{"url": payload["urls"][0], "raw_content": body}], "usage": {"credits": 0}}
    monkeypatch.setattr(module, "_post", post)
    result = module.search_tavily("호주 수도")
    again = module.search_tavily("호주 수도")
    assert len(calls) == 2
    assert result.items == again.items and result.items[0].text == body.strip()
    assert again.diagnostics['cache_hit'] and again.diagnostics['reported_credits'] == 0
    assert again.diagnostics['original_usage']['reported_credits'] == 1
    assert result.items[0].content_kind == "body"
    assert "WRONG" not in json.dumps([i.model_dump() for i in result.items])
    assert result.diagnostics["reported_credits"] == 1


def test_no_body_no_snippet_fallback_and_returned_url_validation():
    url = "https://www.nato.int/a"
    discovered = {url: {"title": "test", "content": "snippet " * 50}}
    assert module.parse_bodies({"answer": "AI " * 100, "results": [
        {"url": url, "content": "snippet " * 100},
        {"url": "https://www.nato.int/unrequested", "raw_content": "body " * 100},
        {"url": "https://evil.org", "raw_content": "body " * 100}]}, discovered, "test", 2) == []


def test_partial_extraction_failure_is_visible(monkeypatch):
    url = "https://www.nato.int/a"
    monkeypatch.setattr(module, "_post", lambda endpoint, payload:
        {"results": [{"url": url, "title": "NATO"}]} if endpoint == "search" else
        {"results": [], "failed_results": [{"url": url, "error": "sensitive provider message"}]})
    result = module.search_tavily("NATO")
    assert not result.items
    assert result.diagnostics["failed_urls"] == [url]
    assert "sensitive" not in str(result)


def test_quota_failure_no_retry_or_secret_error(monkeypatch):
    calls = []
    def post(*args):
        calls.append(args)
        raise HTTPError("https://api.tavily.com/search", 429, "fixture-secret", {}, None)
    monkeypatch.setattr(module, "_post", post)
    result = module.search_tavily("test")
    assert result.error == "HTTP 429" and len(calls) == 1
    assert "fixture-secret" not in str(result)


def test_english_body_is_retained_but_flagged():
    url = "https://www.nato.int/a"
    items = module.parse_bodies({"results": [{"url": url,
        "raw_content": "Sweden joined NATO on a specified date. This is original English article content."}]},
        {url: {"title": "Sweden"}}, "스웨덴 NATO 가입", 1)
    assert items[0].requires_language_review is True


def test_token_redirect_is_disabled():
    assert module._NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.org") is None


def test_alternatives_do_not_create_fake_subject():
    reqs = question_requirements("태양은 항성인가요, 행성인가요?")
    assert [(r["subject"], r["attribute"]) for r in reqs] == [("태양", "classification")]


def test_temperature_question_is_not_classification():
    assert question_requirements("태양계에서 평균 표면 온도가 가장 높은 행성은 수성인가요?") == []


def test_multiword_entities_and_aliases():
    assert claim_subject("유엔 안전보장이사회의 상임이사국은?") == "유엔 안전보장이사회"
    assert claim_subject("파리협정의 발효일은?") == "파리 협정"
    assert contains_subject("호주의 수도는?", "오스트레일리아의 수도는 캔버라이다.")


def test_capital_query_removes_false_premise_without_inventing_answer():
    reqs = question_requirements("호주의 수도는 시드니인가요? 실제 수도를 알려주세요.")
    assert reqs[0]["query"] == "호주 수도"
    assert "시드니" not in reqs[0]["query"] and "캔버라" not in reqs[0]["query"]


def test_unlisted_domain_is_web_not_official():
    assert module.classify_url("https://www.public-reference.com/article")[1] == "web"
    assert module.classify_url("https://nasa.gov.evil.org/article")[1] == "web"


def test_priority_and_host_diversity_without_hard_exclusion():
    rows = [
        {"url": "https://community-reference.com/a", "title": "태양 항성", "score": .8},
        {"url": "https://science.nasa.gov/a", "title": "태양 항성", "score": .8},
        {"url": "https://science.nasa.gov/b", "title": "태양 항성", "score": .9},
        {"url": "https://www.un.org/a", "title": "전혀 관련없는 국제 회의", "score": .01}]
    selected, rejected, details = module.select_candidates(rows, "태양 항성", 3)
    assert list(selected) == ["https://science.nasa.gov/b", "https://community-reference.com/a"]
    assert [r["source_type"] for r in details] == ["government", "web"]
    assert rejected


@pytest.mark.parametrize("addresses", [["127.0.0.1"], ["10.0.0.1"], ["169.254.169.254"],
    ["::1"], ["93.184.216.34", "192.168.0.1"], []])
def test_private_or_mixed_dns_is_never_sent_for_extract(monkeypatch, addresses):
    monkeypatch.setattr(module.socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (ip, 443)) for ip in addresses])
    selected, rejected, _ = module.select_candidates([
        {"url": "https://public-looking.com/a", "title": "태양 항성", "score": .9}], "태양 항성", 2)
    assert not selected and rejected


def test_unknown_source_body_preserves_accurate_source_type():
    url = "https://independent-reference.com/article"
    text = "태양은 항성이다. " + "태양은 여러 행성이 공전하는 천체로 이 원문은 독립 사이트의 본문이다. " * 3
    items = module.parse_bodies({"results": [{"url": url, "raw_content": text}]},
        {url: {"title": "태양 정보"}}, "태양 항성", 1)
    assert items and items[0].source_type == "web"


def test_web_only_entailment_requires_human_review(monkeypatch):
    from app.graph import VerificationGraph
    from app.schemas import Evidence
    graph = VerificationGraph()
    monkeypatch.setattr(graph.nli, "predict", lambda *a: {"label": "supported", "confidence": .99,
        "probabilities": {"supported": .99, "refuted": .005, "neutral": .005}})
    claim = "태양은 항성입니다."
    evidence = Evidence(id="web", text=claim, source="일반 웹", score=1.,
        source_type="web", source_url="https://independent-reference.com/article")
    state = {"question": "태양은 항성인가요?", "answer": claim, "claims": [claim],
        "claim_evidence": {claim: [evidence.model_dump()]}}
    updated = graph._verify(state)
    assert updated["verdicts"][0]["label"] == "supported"
    assert "일반 웹" in updated["stop_reason"]
    assert graph._route_after_verification({**state, **updated}) == "human_review"
    assert updated["revision_history"][-1]["decision"]["action"] == "human_review"
    graph.close()


@pytest.mark.parametrize("text", ["호주 수도 특별구", "호주 수도 특별구의 즐길 거리",
    "호주 수도, 왜 시드니 멜번이 아닐까?",
    "하실 수도 있지만 호주 주요 도시들을 살펴보세요."])
def test_capital_headings_questions_and_modal_are_not_factual_evidence(text):
    from app.services.question_coverage import focus_matches
    assert not focus_matches(question_requirements("호주의 수도는?")[0], text)


@pytest.mark.parametrize("text", ["호주의 수도는 캔버라입니다.", "오스트레일리아의 수도는 캔버라이다.",
    "호주 수도 캔버라에 있는 연방 의회"])
def test_direct_capital_assertions_are_retained(text):
    from app.services.question_coverage import focus_matches
    assert focus_matches(question_requirements("호주의 수도는?")[0], text)
