from datetime import datetime,timezone
from types import SimpleNamespace

from app.schemas import ExternalEvidence
from app.services.evidence_audit import audit_evidence
from app.services.official_clause import official_window,standard_binding
from app.services.official_recall import recall_query,recover_official_windows
from app.services.polarity_audit import audit_polarity
from app.services.statute_question_scope import claim_paragraph
from app.services.tavily_search import official_discovery_scope


def test_w3c_named_standard_canonical_path_and_exact_version():
    query='WCAG 2.2 AAA text contrast ratio'
    title='Web Content Accessibility Guidelines (WCAG) 2.2'
    url='https://www.w3.org/TR/WCAG22/'
    quote='Success Criterion 1.4.6 Contrast (Enhanced)\nLevel AAA: Text must have a contrast ratio of at least 7:1.'
    text='Success Criterion 9.9 Other Topic\nText shall be readable.\n'+quote+'\nSuccess Criterion 9.8 Other Topic\nText must be present.'
    assert official_discovery_scope(query)==('named-standard-publishers',['w3.org'])
    assert official_window(query,url,title,text)==quote
    assert not standard_binding(query,'https://www.w3.org/TR/WCAG20/',title.replace('2.2','2.0'))
    assert not standard_binding(query,'https://www.w3.org/TR/WCAG20/',title)
    assert not standard_binding(query,'https://www.w3.org/WAI/WCAG22/Understanding/contrast-enhanced',title)
    assert not standard_binding(query,'https://w3.org.example.com/TR/WCAG22/',title)
    search=SimpleNamespace(items=[],diagnostics={'providers':{'tavily':{'search_candidates':0}}})
    assert recall_query('WCAG 2.2 AAA 등급 일반 텍스트 대비율은 얼마인가요?',
        {'attribute':'planned_fact','subject':'WCAG 2.2'},query,search)=='WCAG 2.2 text contrast ratio Level AAA normal-size text'


def test_publisher_registry_is_not_specific_to_wcag():
    q='RFC 9200 recipient token request'; url='https://www.rfc-editor.org/rfc/rfc9200.html'
    body='Section 6.2 Request\nThe recipient shall include its token in each request.'
    assert official_window(q,url,'RFC 9200',body)==body
    assert not official_window(q,url.replace('9200','9201'),'RFC 9201',body)


def test_sport_extracts_verbatim_rule_and_keeps_external_language_review(monkeypatch):
    body='A game shall be won by a player with 11 points unless both players have 10 points, when a lead of 2 points is required.'
    text='The Laws of Table Tennis 2.10.1.15 If a racket falls on a court it shall be inspected. 2.11 A GAME 2.11.1 '+body+' 2.12 A MATCH 2.12.1 The match consists of several games.'
    q='table tennis game winning points official rules'
    item=ExternalEvidence(title='ITTF Handbook',url='https://db.ittf.com/doc/handbook.pdf',text=text,score=.8,source_type='web')
    assert official_window(q,item.url,item.title,text)==body
    assert not official_window(q,item.url.replace('ittf.com','itftennis.com'),item.title,text)
    import app.services.official_recall as service
    monkeypatch.setattr(service,'search_tavily',lambda *a,**kw:SimpleNamespace(items=[item],error=None,diagnostics={}))
    usable, review, _=recover_official_windows('탁구는 듀스 때 1점 차로 이기나요?',q)
    assert not usable and review[0]['text']==body and review[0]['verified_publisher_clause']
    assert review[0]['used_for_nli'] is False


def test_statute_paragraph_needs_the_same_reference_and_unchanged_original():
    q='가상법 제3조 제2항은 기준을 7개라고 규정하나요?'
    text='가상법 제3조\n① 기준은 5개이다.\n② 기준은 8개이다.\n③ 기준은 9개이다.'
    ret={'status':'exact_article_found','law':'가상법','article':'제3조','text':text,'url':'https://www.law.go.kr/법령/가상법/제3조'}
    evidence={'text':text,'source_url':ret['url'],'source_type':'government','source':'국가법령정보센터 · 가상법 제3조'}
    c='가상법 제3조 제2항은 기준을 8개라고 규정합니다.'
    assert claim_paragraph(q,c,evidence,ret)=='기준은 8개이다.'
    assert not claim_paragraph(q,c.replace('제2항','제3항'),evidence,ret)
    assert not claim_paragraph(q,c,{**evidence,'text':'기준은 8개이다.'},ret)


def test_open_question_without_yes_no_lead_does_not_require_polarity_review():
    def predict(*args):raise AssertionError('open question has no original yes/no proposition')
    p,_=audit_polarity('처음 사용한 붓의 길이는 몇 센티미터였나요?','현재 근거로 확인하지 못했습니다.',[],predict,proposed_answer='unconfirmed')
    assert p['status']=='not_applicable' and not p['requires_review']
    p,_=audit_polarity('처음 사용한 붓의 길이는 몇 센티미터였나요?','예. 10cm입니다.',[],predict)
    assert p['requires_review']


def test_event_relative_now_is_not_a_request_for_this_years_sources():
    source=[{'source':'법령','source_url':'https://www.law.go.kr/1','text':'선거일 현재 피선거권 요건을 적용한다.','published_at':None}]
    now=datetime(2026,11,23,tzinfo=timezone.utc)
    q='대통령 피선거권의 기준은 선거일 현재 40세인가요?'
    assert not audit_evidence(q,source,now)['date_review_required']
    assert audit_evidence('올해도 '+q,source,now)['date_review_required']
