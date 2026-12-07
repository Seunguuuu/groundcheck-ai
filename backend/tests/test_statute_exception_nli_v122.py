from types import SimpleNamespace

from app.schemas import Evidence
from app.services.statute_exception_nli import exception_scope,recheck


BODY='민법 제157조(기간의 기산점) 기간을 일, 주, 월 또는 연으로 정한 때에는 기간의 초일은 산입하지 아니한다. 그러나 그 기간이 오전 영시로부터 시작하는 때에는 그러하지 아니하다.'
CLAIM='민법 제157조상 기간이 오전 영시로부터 시작하는 때에는 초일을 산입한다.'
URL='https://www.law.go.kr/법령/민법/제157조'


def check_inputs(text=BODY):
    return Evidence(id='original',text=text,source='법령 원문',source_url=URL,score=1.,source_type='government'),{
        'status':'exact_article_found','url':URL,'text':text}


def test_keeps_original_source_and_requires_second_model_agreement():
    original,official=check_inputs()
    raw={'label':'refuted','confidence':.98,'model':'fixture'}
    calls=[]
    def infer(p,h):
        calls.append((p,h))
        return {'label':'supported','confidence':.95,'model':'fixture'}
    refined,audit=recheck(SimpleNamespace(predict=infer),original,CLAIM,official,raw)
    assert refined['label']=='supported' and raw['label']=='refuted'
    assert audit['derived_input_is_original'] is False and original.text==BODY
    assert len(calls)==1 and calls[0][1]==CLAIM
    assert '일, 주, 월 또는 연' in calls[0][0] and '오전 영시' in calls[0][0]


def test_different_condition_object_article_and_mandatory_action_are_not_rewritten():
    original,official=check_inputs()
    for wrong in [CLAIM.replace('영시','한 시'),CLAIM.replace('초일','다른 기간의 초일'),
                  CLAIM.replace('제157조','제156조')]:
        assert exception_scope(original,wrong,official) is None
    bad,receipt=check_inputs(BODY.replace('산입하지','신청하지'))
    assert exception_scope(bad,CLAIM.replace('산입한다','신청한다'),receipt) is None
    assert exception_scope(original.model_copy(update={'source_url':'https://example.org/law'}),CLAIM,official) is None


def test_wrong_support_for_opposite_claim_is_rechecked_as_refutation():
    original,receipt=check_inputs()
    wrong=CLAIM.replace('산입한다','산입하지 아니한다')
    raw={'label':'supported','model':'fixture','confidence':.99}
    fixed,audit=recheck(SimpleNamespace(predict=lambda *a:{'label':'refuted','confidence':.98,'model':'fixture'}),
                        original,wrong,receipt,raw)
    assert fixed['label']=='refuted' and audit['scoped_relation']=='refuted' and raw['label']=='supported'


def test_second_uncertain_prediction_holds_without_claiming_support():
    original,official=check_inputs()
    raw={'label':'refuted','model':'fixture','confidence':.98}
    result,audit=recheck(SimpleNamespace(predict=lambda *a:{'label':'supported','confidence':.63,'model':'fixture'}),
                         original,CLAIM,official,raw)
    assert result['label']=='neutral' and result['requires_review'] and audit['status']=='review'
