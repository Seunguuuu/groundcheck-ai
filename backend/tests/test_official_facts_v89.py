from app.services.classification_relevance import classification_terms
from app.services.official_facts import location_spec, location_passage, official_article
from app.services.polarity_audit import audit_polarity


QUESTION = '강남대학교는 현재 서울에 위치한 학교이다'
ADDRESS = '주소: 우편번호 16979 경기도 용인시 기흥구 강남로 40(구갈동 111) 강남대학교'


def test_same_institution_location_not_classification():
    spec = location_spec(QUESTION)
    assert classification_terms(QUESTION) is None
    assert location_passage(spec, ADDRESS) == 'refuted'
    assert location_passage(spec, '강남대학교는 경기도 용인시 강남로 40에 위치한 사립 대학이다.') == 'refuted'
    for text in [ADDRESS.replace('강남대학교', '다른대학교'), '과거 강남대학교는 서울에 위치한 학교이다',
                 '강남대학교 서울캠퍼스는 서울특별시에 위치해 있다', '강남대학교 재단은 서울에 있다']:
        assert location_passage(spec, text) is None
    item={'id':'office','text':ADDRESS,'source':'공식 주소','source_url':'https://web.kangnam.ac.kr/address',
          'source_type':'government','score':.9}
    for label in ('refuted','neutral','supported'):
        result,_=audit_polarity(QUESTION,'강남대학교는 용인시에 있습니다.',[],
            lambda *_:{'label':label,'confidence':.99}, evidence_candidates=[item])
        assert result['verified_direct_answer']==('no' if label=='refuted' else 'unconfirmed')


def test_exact_legal_article_and_failed_lookup_are_distinct():
    q='대한민국 도로교통법 제148조의3(예시) 내용을 확인해 줘'
    html='<span class="ble">도로교통법</span><div class="lawcon"><p><span>제148조의3(벌칙)</span> ① 예시 문구.</p><p>② 두 번째 항.</p></div>'
    def fetch(url, timeout):
        assert url.startswith('https://www.law.go.kr/LSW/') and 'joNo=014803' in url
        return html.encode()
    result=official_article(q,fetch)
    assert result['status']=='exact_article_found' and '② 두 번째 항' in result['text']
    for content in [html.replace('제148조의3', '제148조'),html.replace('도로교통법','다른법'),'<html>서비스 알림</html>']:
        assert official_article(q,lambda *a,**k:content.encode())['status']=='not_confirmed'
    def fail(*a,**k):
        raise TimeoutError
    assert official_article(q,fail)['status']=='lookup_failed'
