from types import SimpleNamespace

from app.schemas import ExternalEvidence
from app.services import official_recall, tavily_search
from app.services.official_clause import official_window, scoped_search_query
from app.services.verification_followthrough import progress_audit


Q='WCAG 2.2에서 텍스트가 일반 크기일 때, AAA 등급을 적용하면 최소 대비율은 7대 1인가요?'
QUERY='WCAG 2.2 contrast ratio AAA text'
TITLE='Web Content Accessibility Guidelines (WCAG) 2.2'
URL='https://www.w3.org/TR/WCAG22/'
WRONG='Large-scale text and images of large-scale text have a contrast ratio of at least 3:1;'
RIGHT=('#### Success Criterion 1.4.6 Enhanced Contrast\n(Level AAA)\n'
       'Text and images of text must have a contrast ratio of at least 7:1 except for large-scale text. '
       'Large-scale text has a different limit. Decorative images are exempt.')


def test_selects_correct_grade_and_default_target_with_exceptions_intact():
    competing=f'Success Criterion 1.4.3 Minimum Contrast\n(Level AA)\n{WRONG}\n'
    assert official_window(QUERY,URL,TITLE,competing+RIGHT,question=Q)==RIGHT
    assert official_window(QUERY,URL,TITLE,WRONG,question=Q) is None
    assert official_window(QUERY,URL,TITLE,RIGHT.replace('Level AAA','Level AA'),question=Q) is None
    assert official_window(QUERY,URL,TITLE,RIGHT.replace('Text and images of text','Large-scale text'),question=Q) is None
    assert official_window(QUERY,URL,TITLE,RIGHT.replace('except for large-scale text','when possible').split(' Large-scale')[0],question=Q) is None


def test_scope_does_not_depend_on_proposed_answer_or_drop_a_version():
    query_new=scoped_search_query(Q,QUERY+' 7:1')
    assert query_new==scoped_search_query(Q.replace('7대 1','99대 1'),QUERY+' 99:1')
    assert official_window(query_new,URL,TITLE,RIGHT.replace('7:1','8:1'),question=Q)==RIGHT.replace('7:1','8:1')
    assert 'ISO 1234:2022' in scoped_search_query('ISO 1234:2022 B 등급 실내 조건인가요?','ISO 1234:2022 indoor insulation')


def test_other_standard_requires_class_and_multiple_applicability_dimensions():
    question='ISO 1234에서 클래스 B이고 실내의 건조 조건이면 절연 한도는 최소 9인가요?'
    query='ISO 1234 insulation limit Class B dry conditions indoor'
    url='https://www.iso.org/standard/98765.html'
    title='ISO 1234 — Demonstration standard'
    good='Section 7.2 Insulation limit\n(Class B)\nIndoor equipment in dry conditions must meet the insulation limit of at least 12 units.'
    assert official_window(query,url,title,good,question=question)==good
    for bad in [good.replace('dry','wet'),good.replace('Class B','Class A'),good.replace('Indoor','Outdoor')]:
        assert official_window(query,url,title,bad,question=question) is None


def test_only_matching_issuer_clause_can_supply_generation(monkeypatch):
    def item(text,kind='body'):
        return ExternalEvidence(url=URL,title=TITLE,text=text,score=.8,source_type='web',content_kind=kind)
    rows=[item(WRONG),item(RIGHT,'snippet')]
    monkeypatch.setattr(official_recall,'search_tavily',lambda *a,**k:SimpleNamespace(items=rows,error=None,diagnostics={}))
    u,r,a=official_recall.recover_official_windows(Q,scoped_search_query(Q,QUERY))
    assert not u and not any(e.get('verified_publisher_clause') for e in r)
    assert a['clause_scope']['matched_windows']==0 and a['clause_scope']['rejected_windows']==1
    assert progress_audit({}, {'retrieval':[{'official_primary_recall':a}]},[],{},'human_review')['bottleneck']=='scope_mismatch'
    rows.append(item(RIGHT))
    u,r,a=official_recall.recover_official_windows(Q,scoped_search_query(Q,QUERY))
    assert not u and r[0]['text']==RIGHT and r[0]['verified_publisher_clause'] and not r[0]['used_for_nli']


def test_wrong_default_uses_one_existing_extract_slot_for_canonical_html(monkeypatch):
    calls=[]
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            return {'results':[{'url':URL,'title':TITLE,'score':.9,'raw_content':WRONG}]}
        return {'results':[{'url':URL,'raw_content':RIGHT}]}
    monkeypatch.setattr(tavily_search,'_post',post)
    result=tavily_search._official_recall_raw(scoped_search_query(Q,QUERY),3,{})
    assert [e for e,_ in calls]==['search','extract']
    assert calls[1][1]['urls']==[URL]
    assert any(item.text==RIGHT for item in result.items)
