import pytest

from app.services import tavily_search as tavily
from app.services.document_intent import discovery_query, document_role, requested_document


@pytest.mark.parametrize('query,kind,title,file',[
    ('building safety regulations','rules','Building safety regulations','building-regulations.pdf'),
    ('pressure sensor specification','standard','Pressure sensor specification','sensor-specification.docx'),
    ('population statistics dataset','data','Population statistics dataset','population-statistics.xlsx'),
    ('water quality research paper','research','Water quality research paper','water-quality-paper.pdf'),
    ('air quality report','report','Annual air quality report','air-quality-report.pdf'),
])
def test_shared_role_prefers_requested_original_over_a_higher_scored_training_page(monkeypatch,query,kind,title,file):
    monkeypatch.setattr(tavily,'public_host',lambda _:True)
    original=f'https://agency.gov/documents/{file}'
    rows=[{'url':'https://agency.gov/history/documents/training-preparation','title':title+' Training Workshop','score':.99},
          {'url':original,'title':title,'score':.60}]
    assert requested_document(query)==kind and discovery_query(query).startswith(query)
    selected,_,details=tavily.select_candidates(rows,query,1)
    assert list(selected)==[original] and details[0]['document_role']=='matched_file'
    selected,rejected,_=tavily.select_candidates(rows[:1],query,2,strict_documents=True)
    assert not selected and rejected


def test_history_and_plain_topics_keep_normal_sources():
    assert document_role('history of table tennis rules','https://ittf.com/history','History of table tennis')!='background'
    assert discovery_query('why are stars bright')=='why are stars bright'


def test_same_publisher_file_hop_does_not_follow_external_private_or_binary(monkeypatch):
    calls=[]
    parent='https://db.ittf.com/document/388'
    pdf='https://db.ittf.com/public/2026_Statutes.pdf'
    wrong='https://www.itftennis.com/media/2026-rules.pdf'
    q='table tennis game winning points official rules'
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':
            return {'results':[
                {'url':parent,'title':'Document index','score':.9,'raw_content':f'[Current statutes](/public/2026_Statutes.pdf)\n[Foreign rules]({wrong})\n[Private file](https://127.0.0.1/Rules.pdf)\n[Installer](/public/rules.exe)'},
                {'url':'https://www.ittf.com/history/documents/historyoftabletennis','title':'History of table tennis rules','score':.99},
                {'url':'https://www.ittf.com/documents/advanced-rules-preparation','title':'Table tennis rules preparation','score':.98}]}
        return {'results':[{'url':pdf,'raw_content':'A game shall be won by the player first scoring 11 points unless both players score 10 points.'}]}
    monkeypatch.setattr(tavily,'_post',post)
    monkeypatch.setattr(tavily,'public_host',lambda h: True)
    res=tavily._search_network(q+tavily.OFFICIAL_RECALL_SUFFIX,3,(),'basic',3)
    assert len(calls)==2 and calls[0][1]['include_domains']==['ittf.com']
    assert 'statutes' in calls[0][1]['query'] and calls[1][1]['urls']==[pdf]
    assert res.diagnostics['discovered_file_links']==1
    assert {row.url for row in res.items if '11 points' in row.text}=={pdf}


def test_off_topic_document_body_cannot_enter_evidence_from_a_provider_response():
    url='https://gov.uk/history/training.pdf'
    raw={'results':[{'url':url,'raw_content':'The training rules introduce the material in several sections and include exercises for interested participants.'}]}
    assert not tavily.parse_bodies(raw,{url:{'title':'Training workshop'}},'official regulations',2)


def test_normal_document_search_reuses_bundled_prose_and_extracts_only_missing_file(monkeypatch):
    calls=[]
    retained='https://agency.gov/monitoring/air-quality-report'
    file='https://research.edu/air-quality-report.pdf'
    paragraph='The annual air quality report presented measurements taken across the valley during the monitoring season.'
    def post(endpoint,payload):
        calls.append((endpoint,payload))
        if endpoint=='search':return {'results':[
            {'url':retained,'title':'Annual air quality report','raw_content':paragraph,'score':.9},
            {'url':file,'title':'Air quality report','score':.8}]}
        return {'results':[{'url':file,'raw_content':paragraph}]}
    monkeypatch.setattr(tavily,'_post',post)
    monkeypatch.setattr(tavily,'public_host',lambda _:True)
    result=tavily._search_network('annual air quality report',3,(),'basic',3)
    assert calls[0][1]['include_raw_content']=='markdown'
    assert calls[1][1]['urls']==[file] and calls[1][1]['extract_depth']=='advanced'
    assert {i.url for i in result.items}=={retained,file}
