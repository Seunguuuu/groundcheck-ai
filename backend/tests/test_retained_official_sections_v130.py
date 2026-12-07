from app.services import tavily_search
from app.services.official_clause import official_window, scoped_search_query


QUESTION='WCAG 2.2에서 텍스트가 일반 크기일 때, AAA 등급을 적용하면 최소 대비율은 7대 1인가요?'
QUERY=scoped_search_query(QUESTION,'WCAG 2.2 contrast ratio text')
URL='https://www.w3.org/TR/WCAG22'
GUIDE='https://www.w3.org/TR/wcag2mobile-22'
TITLE='Web Content Accessibility Guidelines (WCAG) 2.2'
INTRO='This section explains how to navigate requirements for published accessibility standards.\n\n'
BODY=('#### [1.4.6 Enhanced Contrast](#contrast-enhanced)\n'
      '**(Level AAA)**\n\n'
      'The presentation of [text](#dfn-text) and [images of text](/TR/WCAG22/#dfn-images-of-text) must have a '
      'contrast ratio of at least 7:1, except for the following.\n\n'
      '- **Large Text:** [Large-scale](#dfn-large-scale) text has a separate limit.\n'
      '- **Decorations:** Purely decorative content is exempt.')


def test_scan_late_markup_section_before_generic_clipping(monkeypatch):
    long_body=INTRO*1300+BODY+'\n\n#### Guideline 1.5 Unrelated Requirement\nOther types of media shall be documented.'
    assert long_body.index(BODY)>100_000
    calls=[]
    def provider(endpoint,payload):
        calls.append(endpoint)
        if endpoint=='search':
            return {'results':[{'url':GUIDE,'title':'Guidance on Applying WCAG 2.2 to Mobile','score':.98,'raw_content':INTRO*2},
                               {'url':URL,'title':TITLE,'score':.74,'raw_content':INTRO*2}]}
        return {'results':[{'url':URL,'raw_content':long_body}]}
    monkeypatch.setattr(tavily_search,'_post',provider)
    result=tavily_search._official_recall_raw(QUERY,3,{})
    assert calls==['search','extract']
    assert result.diagnostics['canonical_urls_with_matching_clause']==[URL]
    assert result.diagnostics['final_body_urls']==[URL]
    assert result.items[0].text==BODY
    assert official_window(QUERY,URL,TITLE,result.items[0].text,question=QUESTION)==BODY


def test_even_without_matching_clause_canonical_body_is_not_replaced_by_guide(monkeypatch):
    def provider(endpoint,payload):
        if endpoint=='search':
            return {'results':[{'url':GUIDE,'title':'Guidance on Applying WCAG 2.2 to Mobile','score':.99,'raw_content':INTRO*2},
                               {'url':URL,'title':TITLE,'score':.74,'raw_content':INTRO*2}]}
        return {'results':[{'url':URL,'raw_content':INTRO*2+'Large text must have a contrast ratio of at least 3:1.'}]}
    monkeypatch.setattr(tavily_search,'_post',provider)
    result=tavily_search._official_recall_raw(QUERY,3,{})
    assert result.diagnostics['canonical_urls_retained']==[URL]
    assert not result.diagnostics['canonical_urls_with_matching_clause']
    assert result.diagnostics['final_body_urls']==[URL]
    assert all(not official_window(QUERY,item.url,item.title,item.text,question=QUESTION) for item in result.items)


def test_other_numbered_standard_uses_same_heading_and_markup_rules():
    quote='### 7.1 Insulation limit\n**(Class B)**\n[Indoor](#indoors) equipment must meet the insulation limit of at least 12 units.'
    q='ISO 1234 insulation limit Class B indoor'
    assert official_window(q,'https://www.iso.org/standard/98765.html','ISO 1234 — Standard',
                           quote+'\n### 7.2 Outdoor\nClass C equipment must be tested.')==quote


def test_missing_standard_in_search_reserves_existing_extract_slot(monkeypatch):
    calls=[]
    def provider(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            return {'results':[{'url':GUIDE,'title':'Guidance on Applying WCAG 2.2 to Mobile','score':.99,'raw_content':INTRO*2}]}
        # The API may drop a trailing slash even though it was requested.
        return {'results':[{'url':URL,'raw_content':BODY}]}
    monkeypatch.setattr(tavily_search,'_post',provider)
    monkeypatch.setattr(tavily_search,'public_host',lambda *args:True)
    result=tavily_search._official_recall_raw(QUERY,3,{})
    assert [endpoint for endpoint,_ in calls]==['search','extract']
    assert calls[1][1]['urls']==[URL+'/']
    assert result.diagnostics['canonical_catalog']['discovered_in_search'] is False
    assert result.diagnostics['canonical_catalog']['url_is_evidence'] is False
    assert result.diagnostics['canonical_urls_with_matching_clause']==[URL]
    assert result.items[0].text==BODY


def test_unexpected_return_url_and_empty_body_never_adopt_catalog(monkeypatch):
    def provider(endpoint,payload):
        if endpoint=='search':return {'results':[]}
        return {'results':[{'url':URL.replace('22','21'),'raw_content':BODY},
                            {'url':URL+'/','content':BODY}]}
    monkeypatch.setattr(tavily_search,'_post',provider)
    monkeypatch.setattr(tavily_search,'public_host',lambda *args:True)
    result=tavily_search._official_recall_raw(QUERY,3,{})
    assert result.items==[]
    assert not result.diagnostics['canonical_urls_with_matching_clause']


def test_rfc_uses_numbered_publisher_path_but_opaque_standard_does_not_guess():
    from app.services.official_clause import standard_catalog_entry
    assert standard_catalog_entry('RFC 9110 HTTP semantics')['url']=='https://www.rfc-editor.org/rfc/rfc9110.html'
    assert standard_catalog_entry('ISO 1234 Class B') is None
    assert standard_catalog_entry('WCAG 2.1 또는 WCAG 2.2') is None
    corrected=scoped_search_query(QUESTION,'WCAG 2.1 text contrast ratio')
    assert 'WCAG 2.1' not in corrected
    assert standard_catalog_entry(corrected)['url']==URL+'/'


def test_catalog_does_not_extract_when_search_already_contains_the_clause(monkeypatch):
    calls=[]
    def provider(endpoint,payload):
        calls.append(endpoint)
        return {'results':[{'url':URL,'title':TITLE,'score':.88,'raw_content':BODY}]}
    monkeypatch.setattr(tavily_search,'_post',provider)
    monkeypatch.setattr(tavily_search,'public_host',lambda *args:True)
    result=tavily_search._official_recall_raw(QUERY,3,{})
    assert calls==['search']
    assert result.items[0].text==BODY
