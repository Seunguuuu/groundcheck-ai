from app.schemas import ExternalEvidence
from app.services.source_recall import capital_discovery, foreign_official_candidates


def test_capital_query_drops_injected_city_not_country():
    question='호주의 수도는 시드니인가요?'
    requirement={'subject':'호주','attribute':'planned_fact'}
    assert capital_discovery(question,requirement,'initial')['query']=='national capital of Australia'
    assert capital_discovery(question,requirement,'repair')['query']=='national capital of Australia 공식 원문'
    assert capital_discovery(question,{'subject':'호주','attribute':'count'},'initial') is None


def test_copied_bilingual_evidence_is_not_automatically_verified():
    question='지구에 계절이 생기는 이유는 태양과 지구 사이의 거리 변화뿐인가요?'
    item=ExternalEvidence(title='Seasons',url='https://spaceplace.nasa.gov/seasons/',
        text='The seasons are caused by the tilt of the Earth as it orbits the Sun.',
        source_type='government',score=.1)
    rows=foreign_official_candidates(question,{'subject':'계절'},[item])
    assert len(rows)==1 and rows[0]['text']==item.text and rows[0]['used_for_nli'] is False
    direct='Earth’s 23 degree tilt is the reason for Earth’s seasons.'
    inconsistent=direct+' For winter in a given hemisphere, that hemisphere tilts away from the Sun. For summer, that hemisphere tilts away from the Sun.'
    coherent=direct+' For winter in a given hemisphere, that hemisphere tilts away from the Sun. For summer, that hemisphere tilts toward the Sun.'
    assert foreign_official_candidates(question,{'subject':'계절'},[item.model_copy(update={'text':coherent})])[0]['text']==coherent
    for variant in [item.model_copy(update={'content_kind':'snippet'}),
                    item.model_copy(update={'source_type':'web','url':'https://example.com/seasons'}),
                    item.model_copy(update={'text':'The library recorded a busy summer season for the local events calendar.'}),
                    item.model_copy(update={'text':"There is a different reason for Earth's seasons."}),
                    item.model_copy(update={'text':inconsistent})]:
        assert not foreign_official_candidates(question,{'subject':'계절'},[variant])


def test_financial_result_is_not_a_capital_city_extraction_candidate(monkeypatch):
    from app.services import tavily_search
    monkeypatch.setattr(tavily_search,'public_host',lambda _: True)
    rows=[
        {'url':'https://www.abs.gov.au/business','title':'Private New Capital Expenditure, Australia','score':.99},
        {'url':'https://www.nca.gov.au/about','title':'National capital of Australia','score':.8},
    ]
    selected,reasons,_=tavily_search.select_candidates(rows,'national capital of Australia',4)
    assert list(selected)==['https://www.nca.gov.au/about']
    assert any('자본' in reason for reason in reasons)
