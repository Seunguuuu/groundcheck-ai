from types import SimpleNamespace

import pytest

from app.graph import VerificationGraph
from app.services.body_evidence_roles import auxiliary_scope
from app.services.evidence_trace import valid_input_snapshot
from app.services.nli import input_limit_result


LENGTH = '자료의 길이는 3m이다.'
MASS = '자료의 질량은 4kg이다.'
FOUNDING = '경복궁은 1395년에 창건되었다.'
REBUILD = '경복궁은 1867년에 중건되었다.'


@pytest.mark.parametrize(('claim', 'passage', 'reason'), [
    (LENGTH, MASS, 'distinct_owned_quantity'),
    (FOUNDING, REBUILD, 'distinct_dated_event'),
    ('유물은 2018년에 발견되었다.', '유물은 2019년에 공개되었다.', 'distinct_dated_event'),
    ('규칙은 2023년에 공고되었다.', '규칙은 2024년에 시행되었다.', 'distinct_dated_event'),
])
def test_explicitly_different_whole_relation(claim, passage, reason):
    assert auxiliary_scope(claim, passage)['code'] == reason


@pytest.mark.parametrize(('claim', 'passage'), [
    (FOUNDING, '경복궁은 1394년에 창건되었다.'),
    (FOUNDING, REBUILD+' 경복궁은 1394년에 창건되었다.'),
    (FOUNDING, '경복궁은 1867년에 중건되지 않았다.'),
    (FOUNDING, '창덕궁은 1867년에 중건되었다.'),
    (LENGTH, '자료의 길이는 4m이다.'),
    (LENGTH, '자료의 질량은 약 4kg이다.'),
    (LENGTH, MASS+' 자료의 길이는 4m이다.'),
    (LENGTH, '자료의 높이는 4m이다.'),
    ('유물은 2018년에 공표되었다.', '유물은 2019년에 공개되었다.'),
])
def test_uncertain_or_same_relation_is_never_excluded(claim, passage):
    assert auxiliary_scope(claim, passage) is None


def _predict(label):
    keys = ['supported', 'refuted', 'neutral']
    return {'label': label, 'confidence': .98, 'probabilities': {k: .98 if k==label else .01 for k in keys}}


def _verify(claim, items, outcomes):
    calls = []

    def predict(premise, hypothesis):
        calls.append((premise, hypothesis))
        return outcomes.get(premise, _predict('neutral'))

    evidence = [{'id': f'e{i}', 'source': f'근거 {i}', 'source_url': f'https://example.go.kr/{i}',
                 'source_type': 'government', 'text': text, 'score': .95} for i,text in enumerate(items)]
    graph = object.__new__(VerificationGraph)
    graph.llm = SimpleNamespace(select_question_sentences=lambda *_: None)
    graph.nli = SimpleNamespace(predict=predict)
    result = graph._verify({'question': '이 자료에 대해 설명해 주세요.', 'answer': claim, 'claims': [claim],
                            'claim_evidence': {claim: evidence}, 'question_intents': [],
                            'semantic_claim_evidence': {claim: [item['id'] for item in evidence]}})
    return result['verdicts'][0], calls


def test_direct_support_survives_known_auxiliary_without_faking_raw_nli():
    verdict, calls = _verify(LENGTH, [MASS, LENGTH], {LENGTH: _predict('supported'), MASS: input_limit_result(513)})
    assert calls == [(LENGTH, LENGTH)]
    assert verdict['label'] == 'supported' and verdict['verification_method'] == 'nli'
    direct, aux = verdict['relation_checks']
    assert direct['usable_support'] and direct['evidence_role'] == 'direct_support'
    assert direct['source_url']=='https://example.go.kr/1'
    assert valid_input_snapshot(direct['input_snapshot']) and direct['input_snapshot']['premise']==LENGTH
    assert direct['raw_prediction']==_predict('supported')
    assert aux['evidence_role']=='auxiliary' and not aux['nli_evaluated'] and not aux['held']
    assert aux['evidence']['text']==MASS and 'raw_prediction' not in aux and 'input_snapshot' not in aux


def test_only_auxiliary_is_not_chosen_as_model_evidence():
    verdict, calls = _verify(LENGTH, [MASS], {})
    assert calls==[] and verdict['evidence'] is None
    assert verdict['verification_method']=='insufficient_evidence'
    assert verdict['relation_checks'][0]['scope_reason']['code']=='distinct_owned_quantity'


def test_unknown_companion_keeps_review_and_records_unchanged_direct_support():
    unknown = '자료의 길이는 3m이다. '+('자료의 길이 기준을 설명하는 관련 문장입니다. '*140)
    verdict, calls = _verify(LENGTH, [LENGTH, unknown], {LENGTH:_predict('supported'), unknown:input_limit_result(513)})
    assert calls == [(LENGTH, LENGTH), (unknown, LENGTH)]
    assert verdict['label']=='neutral' and verdict['verification_method']=='insufficient_evidence'
    direct, held = verdict['relation_checks']
    assert direct['usable_support'] and not direct['held']
    assert held['held'] and held['raw_prediction']['input_limit_exceeded']
    assert held['input_snapshot']['premise']==unknown


def test_same_claim_credible_competing_value_blocks_even_partial_support():
    counter = '자료의 길이는 4m이다.'
    verdict, calls = _verify(LENGTH, [LENGTH, counter], {LENGTH:_predict('supported'), counter:_predict('refuted')})
    assert calls == [(LENGTH, LENGTH), (counter, LENGTH)]
    assert verdict['label']=='neutral' and verdict['verification_method']=='insufficient_evidence'
    direct, held = verdict['relation_checks']
    assert not direct['usable_support']
    assert held['held'] and held['competing_refutation'] and held['raw_prediction']==_predict('refuted')


def test_same_claim_credible_competing_event_preserves_conflict():
    counter = '경복궁은 1394년에 창건되었다.'
    verdict, calls = _verify(FOUNDING, [FOUNDING, REBUILD, counter],
                             {FOUNDING:_predict('supported'), counter:_predict('refuted')})
    assert calls == [(FOUNDING, FOUNDING), (counter, FOUNDING)]
    assert verdict['label']=='neutral' and verdict['verification_method']=='conflicting_evidence'
    assert verdict['relation_checks'][1]['raw_prediction']==_predict('refuted')
