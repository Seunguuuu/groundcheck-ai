import pytest

from app.services.statute_question_scope import apply_statute_question_scope


AGE='공직선거법 제15조(선거권) ① 18세 이상의 국민은 대통령 및 국회의원의 선거권이 있다. 다만, 지역구국회의원은 별도 요건을 따른다.\n② 지방선거 기준은 다르다.'
REST='근로기준법 제54조(휴게) ① 사용자는 근로시간이 4시간인 경우에는 30분 이상, 8시간인 경우에는 1시간 이상의 휴게시간을 근로시간 도중에 주어야 한다.\n② 휴게시간은 근로자가 자유롭게 이용할 수 있다.'
MID='민법 제157조(기간의 기산점) 기간을 일, 주, 월 또는 연으로 정한 때에는 기간의 초일은 산입하지 아니한다. 그러나 그 기간이 오전 영시로부터 시작하는 때에는 그러하지 아니하다.'
BASE={'status':'unconfirmed','comparisons':[{'raw_prediction':{'label':'neutral'}}]}


def run(question,text,polarity=None,source_type='government',label='supported',linked=True):
    name,article=text.split()[:2]
    article=article.split('(')[0]
    url='https://www.law.go.kr/법령/'+name+'/'+article
    s={'id':'official','source_type':source_type,'source':'국가법령정보센터 · '+name,'score':1.,'text':text,'source_url':url}
    receipt={'status':'exact_article_found','law':name,'article':article,'url':url,'text':text}
    return apply_statute_question_scope(question,polarity if polarity is not None else BASE,
        [{'label':label,'confidence':.94,'verification_method':'nli','evidence':s if linked else None}], [s],receipt)


@pytest.mark.parametrize('n,answer',[(16,'no'),(18,'yes'),(20,'no')])
def test_age_is_same_requested_threshold_not_individual_eligibility(n,answer):
    q=f'공직선거법 제15조 제1항은 대통령과 국회의원 선거권의 나이 기준을 {n}세 이상으로 정하고 있나요?'
    out=run(q,AGE)
    assert out['verified_direct_answer']==answer and out['comparisons']==BASE['comparisons']
    assert out['statute_scope_proof']['is_nli_verdict'] is False
    assert run(q.replace('대통령과 국회의원','지방의회의원'),AGE) is BASE


@pytest.mark.parametrize('work,amount,unit,answer',[(4,15,'분','no'),(4,45,'분','yes'),(8,30,'분','no'),(8,1,'시간','yes')])
def test_quantity_is_bound_to_the_requested_condition(work,amount,unit,answer):
    q=f'근로기준법 제54조 제1항에 따르면 근로시간이 {work}시간인 경우 휴게시간은 {amount}{unit} 이상이면 되나요?'
    assert run(q,REST)['verified_direct_answer']==answer
    assert run(q.replace('제1항','제2항'),REST) is BASE
    assert run(q,REST.replace('\n②',' 다만, 예외가 있다.\n②')) is BASE


def test_matching_exception_only_and_preserves_conflict_and_provenance_guards():
    q='민법 제157조에서 기간이 오전 0시부터 시작하는 경우에도 첫날은 무조건 빼나요?'
    assert run(q,MID)['verified_direct_answer']=='no'
    assert run(q.replace('오전 0시','오전 1시'),MID) is BASE
    assert run(q,MID,linked=False) is BASE
    assert run(q,MID,source_type='web') is BASE
    assert run(q,MID,label='neutral') is BASE
    assert run(q,MID,{**BASE,'proposed_answer':'yes'})['status']=='unconfirmed'
    assert run(q,MID,{**BASE,'status':'conflict'})['status']=='conflict'


def test_full_article_length_guard_can_be_resolved_by_an_exact_scoped_clause_only():
    q='공직선거법 제15조 제1항은 대통령과 국회의원 선거권의 나이 기준을 16세 이상으로 정하고 있나요?'
    diagnostic={'status':'input_diagnostic_review','comparisons':[{'raw_prediction':{
        'label':'neutral','confidence':0.,'input_limit_exceeded':True,'requires_review':True}}]}
    out=run(q,AGE,diagnostic)
    assert out['verified_direct_answer']=='no' and out['comparisons']==diagnostic['comparisons']
    assert run(q.replace('제1항','제2항'),AGE,diagnostic) is diagnostic
    unsupported={**diagnostic,'comparisons':[{'raw_prediction':{'requires_review':True}}]}
    assert run(q,AGE,unsupported) is unsupported
