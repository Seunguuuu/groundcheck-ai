from datetime import datetime, timezone
from app.services.relation_audit import audit_relations, apply_relation_policy, event_bindings, quantities, neutral_search_query
from app.services.evidence_audit import audit_evidence, diverse_evidence
from app.graph import VerificationGraph
from app.schemas import Evidence


def prediction(label):
    return {"label":label,"confidence":.99,
        "probabilities":{k:.99 if k==label else .005 for k in ("supported","refuted","neutral")}}


def test_event_year_local_binding_not_nearest_other_event():
    evidence = "누리공장은 1997년에 문을 열었고 2019년에 폐쇄되었다."
    rows = event_bindings(evidence)
    assert [(r["event"],r["year"]) for r in rows] == [("개장",1997),("폐쇄",2019)]
    audit = audit_relations("누리공장은 1997년에 폐쇄되었다.",evidence)
    assert audit["requires_review"]
    assert "2019" in audit["checks"][0]["message"]


def test_unknown_event_is_not_proof_and_other_subject_not_compared():
    assert audit_relations("해솔위성은 2024년에 임무를 종료했다.","해솔위성은 2022년에 발사되었다.")["requires_review"]
    assert not audit_relations("가람공장은 1997년에 폐쇄되었다.","누리공장은 2019년에 폐쇄되었다.")["requires_review"]


def test_claim_search_is_attribute_based_not_asserted_wrong_date():
    assert neutral_search_query("누리공장은 1997년에 폐쇄되었다.") == "누리공장 폐쇄 연도"
    assert neutral_search_query("한글은 1443년에 창제되었다.") == "한글 창제 연도"
    assert neutral_search_query("이것은 알 수 없다.") == "이것은 알 수 없다."


def test_reused_source_cache_does_not_report_an_unexecuted_neutral_query():
    graph=VerificationGraph()
    try:
        claim="한글은 1443년에 창제되었다."
        result=graph._retrieve_claim_evidence({"claims":[claim],"external_search_cache":{claim:[]},
            "claim_search_queries":{claim:claim}})
        assert result["claim_retrieval"][0]["query"]==claim
        assert result["claim_retrieval"][0]["cached"]
    finally:graph.close()


def test_ambiguous_event_clause_not_guessed():
    assert event_bindings("공장은 1997년 또는 1998년에 설립되었다.") == []


def test_decimal_unit_and_native_number_equivalence():
    assert quantities("이 병의 용량은 1.5리터이다.")[0]["value"] == "1500.0"
    audit = audit_relations("이 병의 용량은 1500밀리리터이다.","이 병의 용량은 1.5리터이다.")
    assert audit["checks"][0]["status"] == "aligned"
    result, held = apply_relation_policy(prediction("refuted"),audit)
    assert held and result["label"] == "neutral"
    assert quantities("이 강의는 열두 주이다.")[0]["value"] == "12"


def test_units_and_scope_do_not_create_truth():
    audit = audit_relations("버스의 승객은 30명이다.","버스의 좌석은 45개이다.")
    assert not audit["requires_review"]
    assert not audit_relations("병의 용량은 약 2리터이다.","병의 용량은 1.5리터이다.")["requires_review"]
    different = audit_relations("병의 용량은 2리터이다.","병의 용량은 1.5리터이다.")
    assert different["requires_review"]
    assert apply_relation_policy(prediction("supported"),different)[0]["label"] == "neutral"


def test_negation_is_bound_to_action_and_role_not_any_negative_word():
    source = "은솔공연장은 사진 촬영을 허용하지만 동영상 촬영은 금지한다."
    assert audit_relations("은솔공연장은 사진 촬영을 금지한다.",source)["requires_review"]
    assert not audit_relations("은솔공연장은 사진 촬영을 허용한다.",source)["requires_review"]
    assert not audit_relations("은솔자료실은 직원에게 대출을 허용한다.",
        "은솔자료실은 외부인에게 대출을 허용하지 않는다.")["requires_review"]


def test_consistent_nli_refutation_is_not_needlessly_held():
    audit=audit_relations("누리공장은 1997년에 폐쇄되었다.","누리공장은 1997년에 문을 열었고 2019년에 폐쇄되었다.")
    raw=prediction("refuted")
    assert apply_relation_policy(raw,audit)==(raw,False)
    assert apply_relation_policy(prediction("supported"),audit)[1]
    missing=audit_relations("해솔위성은 2024년에 임무를 종료했다.","해솔위성은 2022년에 발사되었다.")
    assert apply_relation_policy(raw,missing)[1]


def item(id, url, text, score=1, date=None):
    return Evidence(id=id,source=id,text=text,score=score,source_url=url,published_at=date).model_dump()


def test_diversity_normalized_duplicates_and_missing_url():
    rows = [item("a","https://a.org/1","첫 근거",1),item("b","https://a.org/2","둘째 근거",.9),
            item("c","https://b.org/1","셋째 근거",.8),item("d","https://c.org/1","첫  근거!",.7)]
    selected = diverse_evidence(rows,3)
    assert [r["id"] for r in selected] == ["a","c","b"]
    assert audit_evidence("질문",rows)["duplicate_body_count"] == 1
    assert audit_evidence("질문",rows)["independence"] == "unverified"


def test_temporal_dates_are_not_trust_or_event_dates():
    rows = [item("a","https://www.a.org/1","본문",date="2025"),item("b",None,"다른 본문")]
    assert audit_evidence("현재 현황?",rows,datetime(2026,10,10,tzinfo=timezone.utc))["date_review_required"]
    assert not audit_evidence("역사적 현황?",rows)["date_review_required"]
    assert audit_evidence("현재 현황?",[],datetime(2026,10,10,tzinfo=timezone.utc))["host_count"] == 0


def test_graph_preserves_raw_prediction_and_abstains_relation_error(monkeypatch):
    graph = VerificationGraph()
    try:
        monkeypatch.setattr(graph.nli,"predict",lambda *a:prediction("supported"))
        claim = "누리공장은 1997년에 폐쇄되었다."
        evidence = item("a","https://a.org/1","누리공장은 1997년에 문을 열었고 2019년에 폐쇄되었다.")
        result = graph._verify({"question":"누리공장의 폐쇄 연도는?","answer":claim,"claims":[claim],"claim_evidence":{claim:[evidence]}})
        verdict = result["verdicts"][0]
        assert verdict["label"] == "neutral"
        assert verdict["relation_checks"][0]["raw_prediction"]["label"] == "supported"
        assert verdict["relation_checks"][0]["held"]
    finally:
        graph.close()
