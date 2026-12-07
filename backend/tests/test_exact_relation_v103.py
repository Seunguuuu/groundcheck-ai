import pytest

from app.services.comparative_scope import pair_comparison_spec, pair_comparison_relation, pair_comparison_search
from app.services.polarity_audit import audit_polarity, original_proposition
from app.services.question_coverage import answer_scope_issues
from app.services.question_planning import exact_relation_plan
from app.services.structured_answer import attribute_fact_instruction
from app.services.supplemental_research import plan_research
from app.services.unit_conversion import unit_conversion_relation, unit_conversion_spec

PAIR='목성은 토성보다 지름이 작다.'
UNIT='1세제곱미터는 100리터이다.'
PAIR_SOURCE='토성은 목성보다 직경이 작습니다.'
UNIT_SOURCE='1 세제곱미터는 1,000 리터에 해당합니다.'


def test_exact_comparison_search_copies_both_subjects_and_not_direction():
    req=exact_relation_plan(PAIR)[0]
    assert req['query']=='목성 토성 지름 비교'
    assert req['focus_terms']==['토성','지름']
    assert pair_comparison_search(PAIR,req,'repair')['query']=='목성 토성 지름 비교 공식 원문'
    ahead=plan_research(PAIR,{},[req['query']],requirements=[req])
    assert ahead[0]['query']=='목성 토성 적도 직경 크기 비교'
    assert not plan_research(PAIR,{},[ahead[0]['query']],requirements=[req])
    bad='토성은 고리가 있다.'
    assert answer_scope_issues(PAIR,[PAIR_SOURCE,bad],[req])==[f'질문 밖 대상의 독립 주장: {bad}']
    assert not exact_relation_plan('꽃 한 송이는 빨갛다.')


@pytest.mark.parametrize('source,expected',[
    (PAIR_SOURCE,'refuted'),
    ('목성은 토성보다 지름이 작습니다.','supported'),
    ('목성은 토성보다 지름이 큽니다.','refuted'),
    ('토성은 지름이 크다.',None),
    ('토성은 목성보다 면적이 작다.',None),
    ('만약 토성은 목성보다 직경이 작다.',None),
    ('토성은 목성보다 직경이 작다. 목성은 토성보다 지름이 작다.',None),
])
def test_paired_original_scope(source,expected):
    assert pair_comparison_relation(pair_comparison_spec(PAIR),source)==expected


@pytest.mark.parametrize('source,expected',[
    (UNIT_SOURCE,'refuted'),
    ('1 m³는 100 L입니다.','supported'),
    ('1000리터는 1세제곱미터에 해당한다.','refuted'),
    ('1 m³는 약 1000 L이다.',None),
    ('1000L(리터)',None),
    ('2 세제곱미터는 2000리터이다.',None),
    ('1 세제곱미터는 1000 밀리리터이다.',None),
    ('1 세제곱미터는 1000리터이다. 반면 단위 설명이 다르다.',None),
])
def test_unit_comparison_uses_written_values_only(source,expected):
    assert unit_conversion_relation(unit_conversion_spec(UNIT),source)==expected


@pytest.mark.parametrize('question,source,kind',[(PAIR,PAIR_SOURCE,'paired_comparison'),(UNIT,UNIT_SOURCE,'unit_conversion')])
def test_raw_nli_must_agree_and_source_tier_stays_enforced(question,source,kind):
    assert original_proposition(question)==(question[:-1],'original_assertion')
    calls=[]
    def run(label,source_type='academic'):
        raw={'label':label,'confidence':.99}
        def predict(p,h):
            calls.append((p,h))
            return raw
        url='https://astro.kasi.re.kr/fixture' if source_type=='academic' else 'https://example.org/fixture'
        audit,_=audit_polarity(question,'',[],predict,proposed_answer='unconfirmed',
            evidence_candidates=[{'text':source,'source_url':url,'source_type':source_type}])
        return audit
    assert run('refuted')['verified_direct_answer']=='no'
    assert calls==[(source,question[:-1])]
    wrong=run('supported')
    assert wrong['verified_direct_answer']=='unconfirmed'
    assert wrong['comparisons'][0]['raw_prediction']['label']=='supported'
    assert wrong['comparisons'][0]['typed_scope']=={'kind':kind,'required_nli_label':'refuted'}
    assert run('neutral')['verified_direct_answer']=='unconfirmed'
    calls.clear()
    assert run('refuted','web')['verified_direct_answer']=='unconfirmed'
    assert calls==[]


def test_unit_generation_asks_for_one_direct_affirmative_and_neutral_search():
    prompt=attribute_fact_instruction(UNIT)
    assert 'facts 한 개의 긍정문' in prompt and '별도 부정문으로 반복하지' in prompt
    req=exact_relation_plan(UNIT)[0]
    assert req['query']=='세제곱미터 리터 단위 환산'
    assert '100' not in req['query']
