from app.services.answer_delivery import response_kind
from app.services.conditional_proposition import condition_matches, conditioned_question
from app.services.polarity_audit import audit_polarity, original_proposition
from app.services.statute_question_scope import exact_requested_paragraph


LAW = '형법 제1조 제2항에 따르면 범죄 후 법률이 바뀌어 형이 가벼워져도 언제나 행위 당시 법을 적용하나요?'
CONSTITUTION = '대한민국헌법 제27조 제4항에 따르면 형사피고인은 유죄판결이 확정될 때까지 유죄로 추정되나요?'
SPORT = '테스트 경기에서 듀스가 없으면 먼저 11점에 도달한 팀이 이기나요?'
DEVICE = '테스트 장치에서 압력이 2 bar일 때 밸브가 열리나요?'


def test_normalization_keeps_complete_condition_and_predicate():
    for question, suffix in [(LAW, '적용한다'), (CONSTITUTION, '추정된다'), (SPORT, '이긴다'), (DEVICE, '열린다')]:
        assert response_kind(question) == 'polar'
        assert original_proposition(question) == (question[:question.rfind(' ')+1] + suffix, 'condition-preserving-v126')
    for question in ['기기를 켜면 제어기가 어디에 있나요?', '압력이 충분하면 밸브가 열리나요 아니면 닫히나요?', '온도가 높아지고 전류가 세면 켜지나요?']:
        assert conditioned_question(question) is None


def test_comparability_preserves_quantity_temporal_limit_and_negation():
    condition = conditioned_question(DEVICE)
    assert condition_matches(condition, '압력이 2 bar일 때 밸브가 열린다.')
    assert not condition_matches(condition, '압력이 3 bar일 때 밸브가 열린다.')
    assert not condition_matches(condition, '압력이 2 bar 이상일 때 밸브가 열린다.')
    assert not condition_matches(conditioned_question(CONSTITUTION), '형사피고인의 유죄판결이 확정될 때 추정 규정 적용이 종료된다.')
    assert not condition_matches(conditioned_question(SPORT), '듀스가 있으면 먼저 11점에 도달한 팀이 이긴다.')
    assert condition_matches(conditioned_question(LAW), '범죄 후 법률이 변경되어 그 행위가 범죄를 구성하지 아니하게 되거나 형이 구법보다 가벼워진 경우에는 신법에 따른다.')


def test_exact_receipt_uses_requested_paragraph_without_rewriting():
    paragraph = '형사피고인은 유죄의 판결이 확정될 때까지는 무죄로 추정된다.'
    text = f'대한민국헌법 제27조\n③ 앞 항의 내용이다.\n④ {paragraph}\n⑤ 다음 항이다.'
    receipt = {'status':'exact_article_found', 'law':'대한민국헌법', 'article':'제27조',
               'url':'https://www.law.go.kr/example', 'text':text}
    source = {'source_type':'government', 'source_url':receipt['url'], 'source':'국가법령정보센터 · 대한민국헌법', 'text':text}
    assert exact_requested_paragraph(CONSTITUTION, source, receipt) == paragraph
    assert exact_requested_paragraph(CONSTITUTION, {**source, 'text':paragraph}, receipt) is None
    assert exact_requested_paragraph(CONSTITUTION, source, {**receipt, 'article':'제28조'}) is None


def test_matching_condition_does_not_promote_neutral_nli():
    question = '안전 모드에서 전원이 차단될 때 표시등이 작동되나요?'
    accepted = '안전 모드에서 전원이 차단될 때 표시등의 작동 여부를 점검해야 한다.'
    rejected = '안전 모드에서 전원이 유지될 때 표시등의 작동 여부를 점검해야 한다.'
    def evidence(text, i):
        return {'id':str(i), 'source':'장비 설명서', 'source_type':'government',
                'source_url':f'https://example.go.kr/manual/{i}', 'text':text}
    seen = []
    def predict(premise, hypothesis):
        seen.append(premise)
        return {'label':'neutral', 'confidence':0.99}
    outcome, _ = audit_polarity(question, '', [], predict, proposed_answer='unconfirmed',
                               evidence_candidates=[evidence(rejected, 1), evidence(accepted, 2)])
    assert seen == [accepted]
    assert outcome['condition_scope']['unmatched_candidate_count'] == 1
    assert outcome['verified_direct_answer'] == 'unconfirmed'
    assert outcome['comparisons'][0]['raw_prediction']['label'] == 'neutral'
