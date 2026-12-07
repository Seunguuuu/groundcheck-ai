from types import SimpleNamespace

import pytest

from app.schemas import ExternalEvidence
from app.services import official_recall, publisher_document


Q='WCAG 2.2에서 일반 크기 텍스트의 AAA 등급 대비율은 7대 1인가요?'
QUERY='WCAG 2.2 enhanced contrast ratio text level AAA'
REQ={'subject':'WCAG 2.2','attribute':'planned_fact','discovery_queries':[QUERY]}
URL='https://www.w3.org/TR/WCAG22/'
TITLE='Web Content Accessibility Guidelines (WCAG) 2.2'
HTML=('''<h4>Success Criterion 1.4.6 Enhanced Contrast</h4><p>(Level AAA)</p>
<p>Text and images of text must have a contrast ratio of at least 7:1, except for the following:</p>
<dl><dt>Large Text</dt><dd>Large-scale text has a different limit.</dd>
<dt>Incidental</dt><dd>Decorative text is exempt.</dd></dl>
<h4>Success Criterion 1.4.7 Audio</h4><p>Unrelated body.</p>''')


def search(*items, **provider):
    return SimpleNamespace(items=list(items),diagnostics={'providers':{'tavily':{'search_candidates':3,**provider}}})


@pytest.mark.parametrize('http_status',[None,429,503])
def test_registered_issuer_can_provide_original_when_canonical_is_absent(monkeypatch,http_status):
    calls=[]
    monkeypatch.setattr(publisher_document,'_get_registered_html',lambda url:calls.append(url) or HTML)
    monkeypatch.setattr(official_recall,'search_tavily',lambda *a,**k:pytest.fail('no second paid search'))
    unrelated=ExternalEvidence(url='https://other.org/review',title=TITLE,text='Non-authoritative overview.',score=.7)
    usable,review,audit=official_recall.recover_after_initial_search(Q,REQ,QUERY,search(unrelated,http_status=http_status))
    assert calls==[URL] and not usable and len(review)==1
    assert review[0]['verified_publisher_clause'] and not review[0]['used_for_nli']
    assert review[0]['original_representation']=='publisher_visible_text'
    assert 'Decorative text is exempt.' in review[0]['text']
    assert review[0]['url']==URL and audit['publisher_direct']['status']=='matched'
    assert audit['publisher_direct']['trigger']=='canonical_absent' and audit['publisher_direct']['paid_requests']==0
    assert audit['clause_scope']['matched_windows']==1 and audit['tavily']=={}


def test_eligible_clause_obtained_by_initial_search_skips_recovery(monkeypatch):
    monkeypatch.setattr(official_recall,'search_tavily',lambda *a,**k:pytest.fail('no second paid search'))
    monkeypatch.setattr(publisher_document,'_get_registered_html',lambda *a:pytest.fail('no unnecessary direct fetch'))
    body=('#### Success Criterion 1.4.6 Enhanced Contrast\n(Level AAA)\n'
          'Text and images of text must have a contrast ratio of at least 7:1 except for large-scale text. '
          'Large-scale text has a different limit.')
    item=ExternalEvidence(url=URL,title=TITLE,text=body,score=.8)
    initial=search(item)
    receipts=official_recall.publisher_clause_receipts(Q,QUERY,initial.items)
    assert len(receipts)==1 and official_recall.recover_after_initial_search(Q,REQ,QUERY,initial,receipts) is None


def test_incomplete_canonical_is_replaced_only_by_its_validated_fixed_receipt(monkeypatch):
    monkeypatch.setattr(publisher_document,'_get_registered_html',lambda url:HTML if url==URL else pytest.fail(url))
    monkeypatch.setattr(official_recall,'search_tavily',lambda *a,**k:pytest.fail('no second paid search'))
    item=ExternalEvidence(url=URL,title=TITLE,text='#### Success Criterion 1.4.7 Audio\nUnrelated body.',score=.8)
    _,review,audit=official_recall.recover_after_initial_search(Q,REQ,QUERY,search(item))
    assert audit['publisher_direct']['trigger']=='canonical_clause_missing'
    evidence={'source_url':URL,'text':review[0]['text']}
    state={'question':Q,'question_evidence':[evidence],'question_retrieval':[
        {'query':'different first pass query','foreign_official_candidates':review}]}
    assert official_recall.retained_publisher_clause(state)==evidence
    evidence['text']='The extracted text has been changed.'
    assert official_recall.retained_publisher_clause(state) is None


def test_failed_direct_read_does_not_retry_when_optional_search_returns_incomplete_canonical(monkeypatch):
    calls=[]
    def unavailable(url):
        calls.append(('direct',url))
        raise TimeoutError
    def existing_search(*_args,**_kwargs):
        calls.append(('search',None))
        return SimpleNamespace(items=[],error=None,diagnostics={
            'canonical_urls_with_body':[URL],'canonical_urls_with_matching_clause':[]})
    monkeypatch.setattr(publisher_document,'_get_registered_html',unavailable)
    monkeypatch.setattr(official_recall,'search_tavily',existing_search)
    usable,review,audit=official_recall.recover_after_initial_search(Q,REQ,QUERY,search())
    assert calls==[('direct',URL),('search',None)] and not usable and not review
    assert audit['publisher_direct']['status']=='fetch_error'
    assert audit['clause_scope']['matched_windows']==0


def test_failed_read_does_not_reissue_paid_search_after_provider_failure(monkeypatch):
    def unavailable(_url):
        raise TimeoutError
    monkeypatch.setattr(publisher_document,'_get_registered_html',unavailable)
    monkeypatch.setattr(official_recall,'search_tavily',lambda *a,**k:pytest.fail('provider already failed'))
    usable,review,audit=official_recall.recover_after_initial_search(Q,REQ,QUERY,search(outcome='failed'))
    assert not usable and not review and audit['publisher_direct']['status']=='fetch_error'


@pytest.mark.parametrize('question',[
    'WCAG에서 AAA 대비율은 7대 1인가요?',
    'WCAG 2.2의 일반적인 개요를 알려 주세요.',
    '지금 WCAG 2.2의 AAA 등급 일반 크기 텍스트 기준을 알려 주세요.',
])
def test_missing_edition_unconstrained_or_unstable_do_not_fetch_registered_issuer(monkeypatch,question):
    monkeypatch.setattr(official_recall,'search_tavily',lambda *a,**k:pytest.fail('provider already failed'))
    monkeypatch.setattr(publisher_document,'_get_registered_html',lambda _:pytest.fail('ineligible direct fetch'))
    assert official_recall.recover_after_initial_search(question,REQ,QUERY,search(http_status=429)) is None
