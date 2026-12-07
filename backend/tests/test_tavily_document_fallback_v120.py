from urllib.error import HTTPError

import pytest

from app.services import tavily_search as tavily


QUERY='table tennis game winning points tie condition official rules'
RULE='A game shall be won by the player or pair first scoring 11 points unless both players or pairs score 10 points.'
PDF='https://db.ittf.com/document/2026_Statutes.pdf'
WORD='https://db.ittf.com/document/rules.docx'
WRONG='https://www.itftennis.com/media/rules.pdf'


@pytest.mark.parametrize('path,mime,expected',[
    ('/public/report.PDF',None,True),('/sheet.xlsx',None,True),('/report.odt',None,True),('/data.csv?lang=en',None,True),
    ('/item/123','application/pdf; charset=UTF-8',True),('/item/123?atchFileId=10',None,True),
    ('/x.zip','text/plain',False),('/document/script.exe',None,False),('/x.html',None,False),
])
def test_document_candidates(path,mime,expected):
    assert tavily.document_candidate('https://example.org'+path,{'content_type':mime}) is expected


def _row(url,title='Table Tennis Rules',raw=None,score=.9):
    return {'url':url,'title':title,'raw_content':raw,'score':score}


def test_official_empty_bundle_recovers_two_formats_in_one_request_and_ignores_foreign_urls(monkeypatch):
    calls=[]
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            return {'results':[_row(PDF),_row(WORD),_row('https://ittf.com/third.pptx',score=.7),_row(WRONG)],
                    'usage':{'credits':1}}
        return {'results':[{'url':url,'raw_content':RULE} for url in [PDF,WORD,WRONG]],'usage':{'credits':2}}
    monkeypatch.setattr(tavily,'_post',post)
    monkeypatch.setattr(tavily,'public_host',lambda h: True)
    result=tavily._search_network(QUERY+tavily.OFFICIAL_RECALL_SUFFIX,3,(),'basic',3)
    assert [name for name,_ in calls]==['search','extract']
    assert calls[0][1]['include_domains']==['ittf.com']
    assert set(calls[1][1]['urls'])=={PDF,WORD}
    assert calls[1][1]['extract_depth']=='advanced' and 'query' not in calls[1][1]
    assert result.diagnostics['document_fallback']['body_pages']==2
    assert result.diagnostics['extract_requests']==1 and result.diagnostics['reported_credits']==3
    assert result.items and all(i.url in {PDF,WORD} and i.text==RULE for i in result.items)


def test_bundle_with_direct_body_has_no_extra_extract_and_broad_search_uses_existing_batch(monkeypatch):
    calls=[]
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        return {'results':[_row(PDF,raw=RULE)]}
    monkeypatch.setattr(tavily,'_post',post)
    monkeypatch.setattr(tavily,'public_host',lambda h: True)
    result=tavily._search_network(QUERY+tavily.OFFICIAL_RECALL_SUFFIX,3,(),'basic',3)
    assert [n for n,_ in calls]==['search'] and result.diagnostics['document_fallback']['status']=='not_needed'
    calls.clear()
    result=tavily._search_network('table tennis game winning points',3,(),'basic',3)
    assert [n for n,_ in calls]==['search','extract'] and calls[1][1]['extract_depth']=='advanced'


def test_failed_file_extract_does_not_retry_or_discard_other_body(monkeypatch):
    calls=[]
    def post(endpoint,payload):
        calls.append(endpoint)
        if endpoint=='extract':raise HTTPError('https://api.tavily.com/extract',503,'server error',{},None)
        existing='The federation held a meeting to prepare the coming tournament and discuss the venue this year.'
        return {'results':[_row('https://ittf.com/event-note',raw=existing),_row(PDF)]}
    monkeypatch.setattr(tavily,'_post',post)
    monkeypatch.setattr(tavily,'public_host',lambda h: True)
    result=tavily._search_network(QUERY+tavily.OFFICIAL_RECALL_SUFFIX,3,(),'basic',3)
    assert calls==['search','extract'] and result.items and result.error is None
    assert result.diagnostics['document_fallback']['http_status']==503
