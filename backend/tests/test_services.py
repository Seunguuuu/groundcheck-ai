from app.services.nli import NLIService
from app.services.retrieval import relevance_score, retrieve
from app.services.web_retrieval import (
    expanded_retrieval_query,
    parse_crossref_response,
    parse_gdelt_response,
    parse_korea_search_response,
    parse_wikipedia_response,
    retrieval_keywords_for_claim,
    wikipedia_search_query,
)


def test_retrieval_prioritizes_related_passage():
    text = "졸업발표는 11월에 열린다.\n\n팀은 최대 4명으로 구성한다."
    results = retrieve("팀은 몇 명까지 가능한가?", text, "규정.txt", top_k=2)
    assert "4명" in results[0].text


def test_heuristic_nli_supports_matching_claim():
    result = NLIService().predict(
        "팀은 2명 이상 4명 이하로 구성할 수 있다.",
        "팀은 최대 4명으로 구성할 수 있다.",
    )
    assert result["label"] in {"supported", "neutral"}
    assert 0 <= result["confidence"] <= 1


def test_claim_specific_retrieval_prefers_relevant_evidence():
    relevant = "달은 지구를 공전하는 자연위성이다."
    unrelated = "서울은 대한민국의 수도이다."

    assert relevance_score("달은 지구의 자연위성이다.", relevant) > relevance_score(
        "달은 지구의 자연위성이다.", unrelated
    )


def test_wikipedia_response_exposes_external_source():
    payload = {
        "query": {
            "pages": [
                {
                    "index": 1,
                    "title": "달",
                    "fullurl": "https://ko.wikipedia.org/wiki/달",
                    "extract": "달은 지구의 자연위성이며 암석질 천체이다.",
                }
            ]
        }
    }

    results = parse_wikipedia_response(
        payload,
        "달은 암석질 천체이다.",
        top_k=1,
    )

    assert results[0].title == "달"
    assert results[0].url.startswith("https://")
    assert "암석질" in results[0].text


def test_wikipedia_query_uses_claim_subject():
    assert wikipedia_search_query("달은 치즈로 만들어졌다.") == "달"
    assert wikipedia_search_query("세종대왕은 괴물이었다.") == "세종대왕"
    assert "암석" in expanded_retrieval_query("달은 치즈로 만들어졌다.")
    assert "광물" in retrieval_keywords_for_claim("달은 치즈로 만들어졌다.")


def test_crossref_response_exposes_academic_source():
    payload = {
        "message": {
            "items": [
                {
                    "title": ["Climate change evidence"],
                    "abstract": "<jats:p>Observed global warming evidence.</jats:p>",
                    "container-title": ["Nature"],
                    "DOI": "10.1000/example",
                    "URL": "https://doi.org/10.1000/example",
                    "issued": {"date-parts": [[2025]]},
                }
            ]
        }
    }

    results = parse_crossref_response(
        payload,
        "Observed global warming evidence",
        top_k=1,
    )

    assert results[0].source_type == "academic"
    assert results[0].publisher == "Nature"
    assert "<jats" not in results[0].text


def test_korea_search_response_exposes_government_source():
    html = """
    <a href="/news/policyNewsView.do?newsId=123">정책 발표 제목</a>
    <a href="/news/policyNewsView.do?newsId=123">
      정부가 공식 통계와 정책 내용을 발표했습니다.
    </a>
    """

    results = parse_korea_search_response(
        html,
        "정부 공식 정책 발표",
        top_k=1,
    )

    assert results[0].source_type == "government"
    assert results[0].url.startswith("https://www.korea.kr/news/")
    assert "공식 통계" in results[0].text


def test_gdelt_response_exposes_news_source():
    payload = {
        "articles": [
            {
                "title": "과학 연구 결과가 발표됐다",
                "url": "https://news.example/article",
                "domain": "news.example",
                "seendate": "20260728T120000Z",
            }
        ]
    }

    results = parse_gdelt_response(payload, "과학 연구 결과", top_k=1)

    assert results[0].source_type == "news"
    assert results[0].publisher == "news.example"
