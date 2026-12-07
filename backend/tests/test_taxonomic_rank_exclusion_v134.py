import pytest

from app.services.evidence_trace import input_snapshot
from app.services.taxonomic_rank_verification import apply_taxonomic_exclusion,verify_taxonomic_exclusion


QUESTION='바다에 사는 예시생물은 포유류이다.'
CLAIM='예시생물은 어류이다.'
LINEAGE='예시생물은 분류학적으로 척삭동물문(Chordata) > 조기어강(Actinopterygii) > 예시어목(Fictaliformes) > 예시어과(Fictalidae)에 속하는 어류입니다.'
IDENTITY='한국 바다에서 사는 예시생물이란 명칭은 넓은 의미로는 예시어과에 속하는 생물을 가리킨다.'


def evidence(text,url='https://example.ac.kr/research'):
    return {'text':text,'source_url':url,'source_type':'academic'}


def verified(claim=CLAIM,lineage=LINEAGE):
    return {'claim':claim,'label':'supported','confidence':.96,'verification_method':'nli','evidence':evidence(lineage),
            'relation_checks':[{'held':False,'input_snapshot':input_snapshot(lineage,claim),
                'raw_prediction':{'model':'test-nli','label':'supported','confidence':.96}}]}


def audit(question=QUESTION):
    return {'status':'unconfirmed','requires_review':True,'verified_direct_answer':'unconfirmed',
            'proposition':question,'comparisons':[]}


def test_exclusion_separate_from_direct_nli_and_body_labels():
    verdicts=[verified(),{'claim':'예시생물은 포유류가 아니다.','label':'neutral','verification_method':'nli'}]
    proof=verify_taxonomic_exclusion(QUESTION,CLAIM,audit(),verdicts,[evidence(IDENTITY)])
    assert proof['observed_class']['record_id']==204 and proof['requested_class']['record_id']==359
    assert proof['observed_class']['dataset_key']==proof['requested_class']['dataset_key']
    result=apply_taxonomic_exclusion(audit(),proof)
    assert result['verified_direct_answer']=='no' and result['direct_nli_audit']==audit()
    assert not proof['is_nli_verdict'] and not proof['changes_body_verdicts']
    assert verdicts[-1]['label']=='neutral'


@pytest.mark.parametrize('bad_identity',[
    IDENTITY.replace('바다','민물'),IDENTITY.replace('예시어과','다른생물과'),
    '한국 바다에서 사는 다른생물은 예시어과에 속하는 생물이다.',
    '한국 바다에서 사는 예시생물은 사진이 있다. 다른생물은 예시어과에 속하는 생물이다.',
    '한국 바다에서 사는 예시생물은 다른생물이 예시어과에 속하는 예와는 다른 대상이다.',
])
def test_no_exclusion_if_identity_is_not_bound(bad_identity):
    assert verify_taxonomic_exclusion(QUESTION,CLAIM,audit(),[verified()],[evidence(bad_identity)]) is None


def test_no_exclusion_when_classes_are_same_or_unregistered_or_body_is_not_supported():
    for q in [QUESTION.replace('포유류','조기어강'),QUESTION.replace('포유류','동물'),QUESTION.replace('포유류','파충류')]:
        assert not verify_taxonomic_exclusion(q,CLAIM,audit(q),[verified()],[evidence(IDENTITY)])
    v=verified();v['relation_checks'][0]['raw_prediction']['label']='neutral'
    assert not verify_taxonomic_exclusion(QUESTION,CLAIM,audit(),[v],[evidence(IDENTITY)])
    assert not verify_taxonomic_exclusion(QUESTION,CLAIM,audit(),[verified()],[evidence(IDENTITY),evidence(LINEAGE+' 다만 이 분류는 철회되었다.')])


def test_real_competing_class_source_vetoes_rank_proof():
    opposition=evidence('예시생물은 포유류이다. 이 진술은 공개된 분류 정보이다.', 'https://other.ac.kr/taxa')
    assert not verify_taxonomic_exclusion(QUESTION,CLAIM,audit(),[verified()],[evidence(IDENTITY),opposition])


def test_other_class_pair_reuses_same_algorithm_and_can_bind_in_one_source():
    q='숲에 사는 다른생물은 양서류이다.'
    claim='다른생물은 조류이다.'
    quote='숲에 사는 다른생물은 분류학적으로 척삭동물문(Chordata) > 조강(Aves) > 예시새과(Fictavidae)에 속하는 조류입니다.'
    proof=verify_taxonomic_exclusion(q,claim,audit(q),[verified(claim,quote)],[evidence(quote)])
    assert proof['observed_class']['record_id']==212 and proof['requested_class']['record_id']==131


@pytest.mark.parametrize(('claim','accepted'),[
    ('예시생물은 예시어과에 속하는 어류이다.',True),
    ('예시생물은 다른생물과에 속하는 어류이다.',False),
    ('예시생물은 예시어과에 속하지 않는 어류이다.',False),
])
def test_optional_family_must_match_the_verified_original_lineage(claim,accepted):
    proof=verify_taxonomic_exclusion(QUESTION,claim,audit(),[verified(claim)],[evidence(IDENTITY)])
    assert bool(proof) is accepted
