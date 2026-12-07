from app.services import tavily_search
from app.services.official_clause import official_window


WCAG_QUERY='WCAG 2.2 text contrast ratio Level AAA normal-size text'
WCAG_URL='https://www.w3.org/TR/WCAG22/'
WCAG_TITLE='Web Content Accessibility Guidelines (WCAG) 2.2'
WCAG_CLAUSE=(
    '#### Success Criterion [1.4.6](#contrast-enhanced) Contrast (Enhanced)\n'
    '**(Level AAA)**\n\n'
    'The visual presentation of [text](#dfn-text) and [images of text](#dfn-images-of-text) '
    'has a contrast ratio of at least 7:1, except for the following:\n\n'
    '- **Large Text:** Large-scale text requires a ratio of at least 4.5:1.\n'
    '- **Incidental:** Purely decorative content is exempt.\n'
    '- **Logotypes:** Brand text has no contrast requirement.'
)
NEXT='#### Guideline 1.5 Unrelated section\nOther presentation requirements are out of scope.'


def test_linked_standard_heading_keeps_body_and_every_exception_verbatim():
    diagnostics={}
    assert official_window(WCAG_QUERY,WCAG_URL,WCAG_TITLE,
        'Editorial material.\n\n'+WCAG_CLAUSE+'\n\n'+NEXT,diagnostics=diagnostics)==WCAG_CLAUSE
    assert diagnostics['status']=='matched' and diagnostics['headings']==2


def test_long_contiguous_non_wcag_clause_is_not_shortened():
    query='ISO 1234 insulation limit Class B indoor'
    url='https://www.iso.org/standard/98765.html'
    title='ISO 1234 — Standard'
    base=('### Clause [7.2](#clause-72) Insulation limit\n(Class B)\n'
          'Indoor equipment must meet the insulation limit of at least 12 units.\n')
    clause=base+('The installation conditions specified in this clause also apply to this procedure.\n'*22)+(
        'The exception for an isolated supply remains applicable.')
    diagnostic={}
    assert len(clause)>1600
    assert official_window(query,url,title,clause+'\n### 7.3 Other requirements\nFootnote.',diagnostics=diagnostic)==clause
    assert diagnostic['oversized_sections']==0
    assert official_window(query,url,title,clause+(' Unrelated note.'*300)) is None


def test_known_gap_after_normative_text_does_not_certify_trailing_clause():
    diagnostics={}
    assert official_window(WCAG_QUERY,WCAG_URL,WCAG_TITLE,WCAG_CLAUSE,
        terminal_complete=False,diagnostics=diagnostics) is None
    assert diagnostics['incomplete_sections']==1
    assert official_window(WCAG_QUERY,WCAG_URL,WCAG_TITLE,
        WCAG_CLAUSE+'\n\n'+NEXT,terminal_complete=False)==WCAG_CLAUSE
    assert official_window(WCAG_QUERY,WCAG_URL,WCAG_TITLE,WCAG_CLAUSE+'\n\n[ … ]\n\n') is None


def test_tavily_canonical_diagnostics_do_not_promote_truncated_generic_paragraph(monkeypatch):
    calls=[]
    def provider(endpoint,payload):
        calls.append(endpoint)
        # Keep the gap immediately after a syntactically complete sentence.
        # The extractor must not convert that prefix into a complete clause.
        return {'results':[{'url':WCAG_URL,'title':WCAG_TITLE,'score':.8,
                           'raw_content':WCAG_CLAUSE+'\n\n[...]\n\nOmitted description.'}]}
    monkeypatch.setattr(tavily_search,'_post',provider)
    monkeypatch.setattr(tavily_search,'public_host',lambda *_:True)
    result=tavily_search._official_recall_raw(WCAG_QUERY,3,{})
    assert calls==['search','extract']
    assert not result.diagnostics['canonical_urls_with_matching_clause']
    assert all(not official_window(WCAG_QUERY,row.url,row.title,row.text) for row in result.items)
    assert any(scan['parts'][0]['incomplete_sections']==1
        for scan in result.diagnostics['canonical_clause_scans'])


def test_tavily_linked_heading_uses_search_bundled_body_without_extract(monkeypatch):
    calls=[]
    def provider(endpoint,payload):
        calls.append(endpoint)
        return {'results':[{'url':WCAG_URL,'title':WCAG_TITLE,'score':.8,'raw_content':WCAG_CLAUSE}]}
    monkeypatch.setattr(tavily_search,'_post',provider)
    monkeypatch.setattr(tavily_search,'public_host',lambda *_:True)
    result=tavily_search._official_recall_raw(WCAG_QUERY,3,{})
    assert calls==['search']
    assert result.items[0].text==WCAG_CLAUSE
    assert result.diagnostics['canonical_clause_scans'][0]['selected_windows']==1
