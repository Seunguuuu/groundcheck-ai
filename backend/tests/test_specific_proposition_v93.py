import pytest

from app.services.classification_relevance import classification_terms
from app.services.polarity_audit import audit_polarity
from app.services.specific_proposition import proposition_scope, scoped_relation


CAPITAL='호주의 수도는 시드니인가요?'
PLANET='명왕성은 현재 태양계의 아홉 번째 행성이다.'
CAPITAL_BODY='오스트레일리아 연방(영어: Commonwealth of Australia, 문화어: 오스트랄리아련방), 줄여서 오스트레일리아, 혹은 호주(한국 한자: 濠洲)는 오스트레일리아 대륙 본토와 태즈메이니아섬, 그리고 인도양과 태평양의 많은 섬으로 이루어진 주권국이며 오세아니아에서 1번째, 세계에서 6번째로 면적이 넓은 나라이다. 북쪽에는 인도네시아와 동티모르, 파푸아뉴기니, 북동쪽에는 솔로몬 제도와 바누아투, 누벨칼레도니, 그리고 남동쪽에는 뉴질랜드가 있다. 수도는 캔버라이고, 주요 도시로는 시드니, 멜버른, 브리즈번, 퍼스, 골드코스트, 애들레이드 등이 있다.'
PLANET_BODY='1930년 발견 이후 태양계(太陽系)의 9번째 행성으로서 명왕성(冥王星)으로 불렸으나, 2006년 국제천문연맹(IAU)의 행성분류법이 바뀜에 따라 행성의 지위를 잃고 왜소행성(dwarf planet)으로 분류되었다.'


@pytest.mark.parametrize('question,source,result',[
    (CAPITAL,CAPITAL_BODY,'refuted'),
    (CAPITAL,'호주의 수도는 시드니입니다. 다른 큰 도시도 있다.','supported'),
    ('캐나다의 수도는 토론토인가요?','캐나다의 수도는 오타와입니다.','refuted'),
    (CAPITAL,'우리 세종시와 호주의 행정수도인 캔버라는 여러 차이가 있습니다.',None),
    (CAPITAL,'호주의 수도는 멜버른이었다.',None),
    (CAPITAL,'호주의 수도는 캔버라와 시드니입니다.',None),
    (CAPITAL,'호주의 수도는 캔버라이다. 호주의 수도는 시드니이다.',None),
    (CAPITAL,'호주는 한 나라이다. 뉴질랜드는 다른 나라이다. 수도는 웰링턴이다.',None),
    (PLANET,PLANET_BODY,'refuted'),
    (PLANET,'1930년 발견한 명왕성은 한때 태양계의 아홉 번째 행성이었다.',None),
    (PLANET,'명왕성은 현재 태양계의 9번째 행성이다.','supported'),
    (PLANET,'태양계의 9번째 행성으로서 다른천체으로 불렸으나, 명왕성은 행성의 지위를 잃었다.',None),
])
def test_explicit_scope(question,source,result):
    assert classification_terms(question) is None
    assert scoped_relation(proposition_scope(question),source)==result


@pytest.mark.parametrize('question,premise',[(CAPITAL,CAPITAL_BODY),(PLANET,PLANET_BODY)])
@pytest.mark.parametrize('label,expected',[('refuted','no'),('neutral','unconfirmed')])
def test_typed_candidate_still_requires_nli(question,premise,label,expected):
    calls=[]
    def nli(text,claim):
        calls.append(text)
        return {'label':label,'confidence':.95}
    result,_=audit_polarity(question,'',[],nli,proposed_answer='unconfirmed',evidence_candidates=[
        {'text':premise,'source_url':'https://www.nasa.gov/example','source_type':'government','content_kind':'body'},
    ])
    assert calls==[premise], result
    assert result['verified_direct_answer']==expected
