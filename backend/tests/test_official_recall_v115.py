from types import SimpleNamespace

from app.schemas import ExternalEvidence
from app.services import official_recall, tavily_search
from app.services.evidence_pipeline import evidence_pipeline
from app.services.official_review_rank import review_rank


def item(url, text, kind='government', content='body'):
    return ExternalEvidence(url=url,title='Agency report',text=text,score=.5,
                            source_type=kind,content_kind=content)


def search(*items, http_status=None):
    return SimpleNamespace(items=list(items),diagnostics={'providers':{'tavily':{
        'search_candidates':4,'http_status':http_status}}})


def test_recall_uses_neutral_alternate_only_after_primary_body_gap():
    req={'subject':'무인 탐사선','attribute':'planned_fact','discovery_queries':['탐사선 착륙','space probe landing timeline']}
    question='무인 탐사선은 언제 착륙했나요?'
    assert official_recall.recall_query(question,req,'무인 탐사선 착륙',search())=='space probe landing timeline'
    assert official_recall.recall_query(question,req,'무인 탐사선 착륙',search(http_status=429)) is None
    assert official_recall.recall_query('나의 개인정보를 알아봐',req,'무인 탐사선 착륙',search()) is None
    assert official_recall.recall_query(question,req,'무인 탐사선 착륙',search(item('https://nasa.gov/report','무인 탐사선 착륙 기사'))) is None


def test_single_raw_request_uses_safe_allowlist_and_never_provider_answer(monkeypatch):
    calls=[]
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        return {'answer':'provider answer must be ignored','usage':{'credits':1},'results':[
            {'url':'https://www.esa.int/article','title':'Probe landing timeline','score':.9,
             'content':'Probe landing', 'raw_content':'The probe landing marked the first touchdown of the mission. The probe transmitted its signal after landing.'},
            {'url':'https://esa.int.example.com/fake','title':'Probe landing timeline','score':.99,
             'raw_content':'The probe never landed.'},
            {'url':'https://www.nasa.gov/no-body','title':'Probe landing timeline','score':.9,
             'content':'A search result without any raw body.'}]}
    monkeypatch.setattr(tavily_search,'_post',post)
    monkeypatch.setattr(tavily_search,'public_host',lambda host: True)
    result=tavily_search._search_network('probe landing timeline'+tavily_search.OFFICIAL_RECALL_SUFFIX,3,(),'advanced',3)
    assert len(calls)==1 and calls[0][0]=='search'
    assert calls[0][1]['search_depth']=='basic' and calls[0][1]['include_raw_content']=='markdown'
    assert calls[0][1]['include_answer'] is False
    assert {row.url for row in result.items}=={'https://www.esa.int/article'}
    assert result.diagnostics['extract_requests']==0 and result.diagnostics['reported_credits']==1
    assert tavily_search.classify_url('https://db.ittf.com/doc')[1]=='web'


def test_review_original_is_not_nli_input_or_automatic_adoption(monkeypatch):
    url='https://db.ittf.com/public/document.pdf'
    body='A table tennis game shall be won by the player first scoring eleven points unless both players score ten points.'
    monkeypatch.setattr(official_recall,'search_tavily',lambda *a,**kw:tavily_search.TavilyResult(items=[
        item(url,body,'web'),item('https://gov.uk/metadata','table tennis game points scoring','government','metadata')],
        diagnostics={'search_candidates':2,'body_passages':1}))
    usable,review,audit=official_recall.recover_official_windows('탁구 경기 점수는 얼마인가요?', 'table tennis game points scoring')
    assert not usable and review[0]['text']==body and review[0]['used_for_nli'] is False
    audit['adopted_windows']=0
    overview=evidence_pipeline({'status':'no_claims','answer':'','answer_coverage':{
        'retrieval':[{'official_primary_recall':audit}]}})
    assert overview['attempts'][1]['review_windows']==1
    assert overview['attempts'][1]['adopted_windows']==0
    assert overview['admission']['retained_windows']==0


def test_scoped_review_prefers_actual_requested_value_over_heading_or_off_topic_rules():
    year='Philae comet landing year'
    assert review_rank(year,'Rosetta-Philae','Comet 67P/Churyumov-Gerasimenko') is None
    assert review_rank(year,'Rosetta-Philae','The Philae spacecraft landed on the comet on 12 November 2014.') is not None
    rules='table tennis game score official rules'
    assert review_rank(rules,'Table tennis rules','**Table tennis serves and service rules**') is None
    assert review_rank(rules,'Olympic Games Qualification System','Athletes must comply with the same eligibility rules.') is None
    sentence='A game shall be won by the player first scoring 11 points unless both players score 10 points.'
    assert review_rank(rules,'Table tennis official handbook',sentence) is not None
    assert review_rank(rules,'Basketball official handbook',sentence) is None


def test_sport_authority_raw_windows_rank_before_same_host_collapse(monkeypatch):
    calls=[]
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        return {'results':[
            {'url':'https://www.ittf.com/missing','title':'Table tennis game points rules','score':.99},
            {'url':'https://www.ittf.com/old-draft','title':'Table tennis game points rules','score':.90,
             'raw_content':'Members of the federation travelled to the meeting to discuss preparation for the event.'},
            {'url':'https://www.ittf.com/laws','title':'Table tennis official handbook','score':.60,
             'raw_content':'A game shall be won by the player or pair first scoring 11 points unless both players or pairs score 10 points.'},
            {'url':'https://www.olympics.com/news/rules','title':'Table tennis rules','score':1,
             'raw_content':'A game shall be won by the player or pair first scoring 11 points unless both players or pairs score 10 points.'},
            {'url':'https://www.itftennis.com/media/rules.pdf','title':'2026 Rules of Tennis','score':1,
             'raw_content':'The first player to win ten points shall win the tie-break provided there is a margin of two points.'}]}
    monkeypatch.setattr(tavily_search,'_post',post)
    dns=[]
    monkeypatch.setattr(tavily_search,'public_host',lambda host: dns.append(host) or True)
    result=tavily_search._search_network('table tennis game winning points official rules'+tavily_search.OFFICIAL_RECALL_SUFFIX,3,(),'basic',3)
    assert len(calls)==1 and result.diagnostics['extract_requests']==0
    assert calls[0][1]['include_domains']==['ittf.com']
    assert {i.url for i in result.items}=={'https://www.ittf.com/laws'}
    assert result.diagnostics['bundled_body_urls']==2 and result.diagnostics['primary_pages_with_body']==2
    assert dns==['www.ittf.com']


def test_space_authority_focus_is_not_used_for_unrelated_academic_questions():
    lane,domains=tavily_search.official_discovery_scope('asteroid probe landing date')
    assert lane=='mission-agencies' and 'esa.int' in domains and 'nature.com' not in domains
    lane,domains=tavily_search.official_discovery_scope('basalt mineral composition')
    assert lane=='broad-institutions' and 'nature.com' in domains


def test_original_sport_and_requested_attribute_override_wrong_model_synonym_without_copying_answer():
    req={'subject':'탁구 게임','attribute':'planned_fact','discovery_queries':['tennis tie break score']}
    q='현행 일반 탁구 게임은 듀스가 없으면 21점 선취로 끝나나요?'
    query=official_recall.recall_query(q,req,q,search())
    assert query=='table tennis game winning points tie condition official rules'
    assert tavily_search.official_discovery_scope(query)[1]==['ittf.com']
    assert tavily_search.official_discovery_scope('tennis game score official rules')[1]==['itftennis.com']
    assert official_recall.recall_query('탁구와 테니스 규칙 차이는?',req,q,search()) is None
    unrelated=item('https://www.usgs.gov/fixture','An unrelated government page.')
    assert official_recall.recall_query(q,req,q,search(unrelated))==query


def test_own_rulebook_scope_is_not_inserted_into_the_original_excerpt(monkeypatch):
    url='https://db.ittf.com/public/2026_Statutes.pdf'
    body='A game shall be won by the player first scoring 11 points unless both players score 10 points.'
    doc=item(url,body,'web').model_copy(update={'title':'2026 ITTF Statutes'})
    old=item('https://www.itftennis.com/media/rules.pdf',body,'web').model_copy(update={'title':'Rules of Tennis'})
    monkeypatch.setattr(official_recall,'search_tavily',lambda *a,**kw:tavily_search.TavilyResult(items=[doc,old]))
    usable,review,_=official_recall.recover_official_windows('탁구의 승리 점수는?', 'table tennis game winning points official rules')
    assert not usable and [(r['url'],r['title'],r['text'],r['used_for_nli']) for r in review]==[
        (url,'2026 ITTF Statutes',body,False)]
