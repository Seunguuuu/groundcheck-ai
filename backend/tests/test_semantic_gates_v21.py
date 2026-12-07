import pytest
from app.services.verification_policy import comparison_guard,apply_classification_policy
from app.schemas import Evidence


def test_unparsed_event_requires_a_real_semantic_gate():
    c='가상기구는 2001년에 출범했다.';p='가상기구는 2001년에 정식 기구가 되었다.'
    assert comparison_guard(c,p)
    assert comparison_guard(c,p,for_semantic_selection=True) is None
    assert comparison_guard(c,p,semantic_confirmed=True) is None


@pytest.mark.parametrize('flag',['for_semantic_selection','semantic_confirmed'])
def test_semantic_flag_does_not_allow_explicit_other_event(flag):
    assert comparison_guard('연구자는 2001년에 연구를 발표했다.',
        '연구자는 1990년에 태어났다.',**{flag:True})
    assert comparison_guard('표본국은 2001년에 기구에 가입했다.',
        '표본국은 2001년에 가입초청협정에 서명했다.',**{flag:True})


def test_opposing_class_can_reach_nli_but_cannot_be_forced_true_or_false():
    c='가상동물은 어류이다.';p='가상동물은 포유류이다.'
    assert comparison_guard(c,p)
    assert comparison_guard(c,p,for_semantic_selection=True) is None
    raw={'label':'refuted','confidence':.91}
    assert apply_classification_policy(c,p,raw)==(raw,False)
    held,flag=apply_classification_policy(c,p,{'label':'supported','confidence':.99})
    assert held['label']=='neutral' and flag


@pytest.mark.parametrize('model_label',['neutral','refuted'])
def test_unknown_event_never_manufactures_support_in_graph(monkeypatch,model_label):
    from app.graph import VerificationGraph
    g=VerificationGraph();c='가상기구는 2001년에 출범했다.'
    e=Evidence(id='e',source='원문',source_url='https://example.gov',source_type='government',
        text='가상기구는 2002년에 정식 기구가 되었다.',score=.8)
    seen=[]
    def predict(*a):
        seen.append(a)
        return {'label':model_label,'confidence':.91,'probabilities':{
            'supported':0.,'neutral':1. if model_label=='neutral' else .09,'refuted':.91 if model_label=='refuted' else 0.}}
    monkeypatch.setattr(g.nli,'predict',predict)
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    state={'question':'가상기구 출범 연도는?','answer':c,'claims':[c],'iteration':0,
        'claim_evidence':{c:[e.model_dump()]}}
    assert g._verify(state)['verdicts'][0]['verification_method']=='insufficient_evidence'
    assert not seen
    result=g._verify({**state,'semantic_claim_evidence':{c:['e']}})
    assert len(seen)==1 and result['verdicts'][0]['label']==model_label
    g.close()


def test_explicit_nonoccurrence_without_alternative_date_can_be_compared():
    c='가상기구는 2001년에 설립되었다.';p='가상기구는 설립된 적이 없다.'
    assert comparison_guard(c,p)
    assert comparison_guard(c,p,semantic_confirmed=True) is None


def test_semantics_never_bypasses_language_guard():
    assert comparison_guard('가상기구는 2001년에 출범했다.',
        'The imaginary organization became an official body in 2001 and operated for many years.',
        semantic_confirmed=True)


def test_retrieval_audit_distinguishes_filters_and_candidate_budget():
    from app.schemas import ExternalEvidence
    from app.services.semantic_selection import select_passages
    items=[ExternalEvidence(title='자료',url=f'https://example.gov/{i}',text=f'가상대상은 분류{i}이다.',score=.5)
        for i in range(30)]
    items.append(ExternalEvidence(title='메타',url='https://example.gov/meta',text='검색 제목입니다.',score=.5,content_kind='snippet'))
    _,audit=select_passages('가상대상 분류는?',{'subject':'가상대상','query':'가상대상 분류'},items,lambda *a:[])
    assert audit['candidates']==24 and audit['eligible_pool_size']==30 and audit['budget_omitted']==6
    assert audit['prefiltered'][0]['reason']=='검색 요약·서지 메타데이터'


def test_saved_legacy_result_does_not_gain_current_version():
    from app.schemas import VerifyResponse
    from app.version import PIPELINE_VERSION
    values={'thread_id':'old','status':'no_claims','answer':'확인 불가','iteration':0,'verdicts':[]}
    assert VerifyResponse(**values).pipeline_version is None
    assert VerifyResponse(**values,answer_coverage={'pipeline_version':PIPELINE_VERSION}).pipeline_version==PIPELINE_VERSION


def test_graph_preserves_raw_false_support_and_discloses_class_guard(monkeypatch):
    from app.graph import VerificationGraph
    g=VerificationGraph();c='가상동물은 어류이다.'
    e=Evidence(id='e',source='원문',source_url='https://example.gov',source_type='government',
        text='가상동물은 포유류이다.',score=.8)
    monkeypatch.setattr(g.nli,'predict',lambda *a:{'label':'supported','confidence':.99,
        'probabilities':{'supported':.99,'refuted':.005,'neutral':.005}})
    monkeypatch.setattr(g.llm,'select_question_sentences',lambda *a:[0])
    result=g._verify({'question':'가상동물은 어류인가요?','answer':c,'claims':[c],'iteration':0,
        'claim_evidence':{c:[e.model_dump()]},'semantic_claim_evidence':{c:['e']}})
    v=result['verdicts'][0]
    assert v['label']=='neutral' and v['relation_checks'][0]['classification_guard_held']
    assert v['relation_checks'][0]['raw_prediction']['label']=='supported'
    assert '분류' in v['explanation']
    from app.version import PIPELINE_VERSION
    assert result['answer_coverage']['pipeline_version']==PIPELINE_VERSION
    g.close()


@pytest.mark.parametrize('question',['? ', '질문'*1001])
def test_invalid_question_is_rejected_before_paid_pipeline(question):
    from app.schemas import VerifyRequest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):VerifyRequest(question=question)


def test_nonoccurrence_in_other_year_does_not_refute_target_year():
    c='가상기구는 2001년에 설립되었다.'
    assert comparison_guard(c,'가상기구는 2002년에 설립되지 않았다.',semantic_confirmed=True)
    assert comparison_guard(c,'가상기구는 2001년에 설립되지 않았다.',semantic_confirmed=True) is None
    assert comparison_guard(c,'가상기구는 2002년에 설립되었다.',semantic_confirmed=True) is None


def test_unrelated_negative_word_does_not_hide_valid_counterevidence():
    assert comparison_guard('가상기구는 2001년에 설립되었다.',
        '가상기구는 2002년에 설립되었지만 재산은 없다.',semantic_confirmed=True) is None
