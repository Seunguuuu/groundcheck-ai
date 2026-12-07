from app.schemas import ExternalEvidence
from app.services.answer_extraction import recover_generation
from app.services.official_recall import causal_review_receipts, publisher_clause_receipts
from app.services.tavily_search import parse_bodies
from app.services.publisher_document import read_registered_clause


Q='WCAG 2.2에서 일반 크기 텍스트의 AAA 등급 대비율은 7대 1인가요?'
QUERY='WCAG 2.2 enhanced contrast ratio text level AAA'
URL='https://www.w3.org/TR/WCAG22/'
TITLE='Web Content Accessibility Guidelines (WCAG) 2.2'
BODY=('#### Success Criterion 1.4.6 Contrast (Enhanced)\n(Level AAA)\n'
      'Text and images of text must have a contrast ratio of at least 7:1 except for large-scale text. '
      'Large-scale text has a different limit. Decorative images are exempt.')


def test_publisher_clause_passes_alongside_body_with_explicit_review_receipt():
    items=[ExternalEvidence(url=URL,title=TITLE,text=BODY,score=.8)]
    receipts=publisher_clause_receipts(Q,QUERY,items)
    assert len(receipts)==1 and receipts[0]['text']==BODY
    assert receipts[0]['verified_publisher_clause'] and not receipts[0]['used_for_nli']
    state={'question':Q,'question_retrieval':[{'query':QUERY,'foreign_official_candidates':receipts}],
           'question_evidence':[{'id':'matching','source_url':URL,'text':BODY,'source_type':'web'}]}
    answer,update=recover_generation(state,lambda:'')
    assert answer==BODY and update['answer_recovery']['method']=='issuer-clause-review-v145'
    assert update['answer_recovery']['requires_review'] is True
    state['question_evidence'][0]['text']=BODY.replace('7:1','999:1')
    assert recover_generation(state,lambda:'')==('',{})


def test_publisher_receipt_excludes_summary_and_wrong_edition():
    items=[ExternalEvidence(url=URL,title=TITLE,text=BODY,score=.8,content_kind='snippet'),
           ExternalEvidence(url=URL.replace('22','21'),title=TITLE,text=BODY,score=.8)]
    assert publisher_clause_receipts(Q,QUERY,items)==[]


def test_tavily_preserves_original_faq_heading_and_answer_for_review_only():
    question='달의 위상 변화는 지구의 그림자가 달을 가리기 때문에 발생한다.'
    url='https://science.nasa.gov/moon/example/'
    faq=('### Are Moon phases caused by shadows from Earth?\n\n'
         'No. Earth’s shadow affects the apparent shape of the Moon during a lunar eclipse.')
    raw='# Background\n\nDescription of the space publication.\n\n'+faq+'\n\n### Next section\n\nDifferent material.'
    diagnostics=[]
    items=parse_bodies({'results':[{'url':url,'raw_content':raw}]},{url:{'title':'Original Moon Questions'}},
                      '"달의 위상 변화" 지구의 그림자 원인 여부 공식 원문',1,diagnostics=diagnostics)
    assert any(item.text==faq and item.requires_language_review for item in items)
    assert diagnostics[0]['foreign_causal_faq_windows_reserved']==1
    receipts=causal_review_receipts(question,items)
    assert receipts and receipts[0]['text']==faq and receipts[0]['used_for_nli'] is False


def test_direct_html_keeps_all_exceptions_and_never_guesses_canonical_domain():
    html=('''<html><head><title>no evidence</title></head><body>
          <nav>unrelated content</nav><section>
          <h4>Success Criterion <a href="#x">1.4.6</a> Contrast (Enhanced)</h4>
          <p>(Level AAA)</p><p>Text and images of text have a contrast ratio of at least 7:1, except for the following:</p>
          <dl><dt>Large Text</dt><dd>Large-scale text has a different limit.</dd>
          <dt>Incidental</dt><dd>Decorative text is exempt.</dd></dl>
          </section><h4>Success Criterion 1.4.7 Audio</h4><p>Unrelated body.</p></body></html>''')
    calls=[]
    def fetch(url):
        calls.append(url)
        return html
    receipt,audit=read_registered_clause(Q,QUERY,fetch=fetch)
    assert calls==[URL] and audit['status']=='matched' and audit['paid_requests']==0
    assert 'Decorative text is exempt.' in receipt['text'] and 'Unrelated body' not in receipt['text']
    assert not receipt['used_for_nli']
    assert read_registered_clause(Q,QUERY.replace('2.2','2.1'),fetch=fetch)[0] is None
    assert len(calls)==1


def test_current_canonical_body_gap_invokes_no_second_paid_search(monkeypatch):
    from types import SimpleNamespace
    from app.services import official_recall
    import app.services.publisher_document as module
    calls=[]
    monkeypatch.setattr(official_recall,'search_tavily',lambda *_args,**_kwargs:
        calls.append('search') or SimpleNamespace(items=[],error=None,diagnostics={
            'canonical_urls_with_body':[URL],'canonical_urls_with_matching_clause':[]}))
    html='<h4>Success Criterion 1.4.6 Enhanced Contrast</h4><p>(Level AAA)</p><p>Text and images of text must have a contrast ratio of at least 7:1 except for large-scale text. Large-scale text has a different limit.</p>'
    monkeypatch.setattr(module,'_get_registered_html',lambda _:calls.append('issuer') or html)
    usable,review,audit=official_recall.recover_official_windows(Q,QUERY)
    assert calls==['search','issuer'] and not usable and review[0]['verified_publisher_clause']
    assert audit['clause_scope']['matched_windows']==1 and audit['publisher_direct']['paid_requests']==0
