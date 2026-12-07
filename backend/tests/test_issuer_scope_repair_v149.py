from copy import deepcopy

import pytest

from app.schemas import ExternalEvidence
from app.services.evidence_trace import text_hash
from app.services.issuer_scope_repair import repair_issuer_scope
from app.services.official_recall import publisher_clause_receipts
from app.services.publisher_clause_nli import admit_issuer_claims
from app.services.structured_answer import build_structure


Q = '웹 접근성 지침 WCAG 2.2에서 텍스트가 일반 크기일 때, AAA 등급을 적용하면 최소 대비율은 7대 1인가요?'
DRAFT = '웹 접근성 지침 WCAG 2.2의 AAA 등급에서 텍스트 및 텍스트 이미지의 시각적 표시는 최소 7대 1의 대비율을 가집니다.'
BODY = ('#### Success Criterion 1.4.6 Contrast (Enhanced)\n(Level AAA)\n'
        'The visual presentation of text and images of text has a contrast ratio of at least 7:1, except for the following:\n'
        'Large Text\nLarge-scale text and images of large-scale text have a contrast ratio of at least 4.5:1;\n'
        'Text that is part of a logo or brand name has no contrast requirement.')


def subject(draft=DRAFT, question=Q, body=BODY, title='WCAG 2.2',
            url='https://www.w3.org/TR/WCAG22/', query='WCAG 2.2 contrast ratio Level AAA normal-size text'):
    e=ExternalEvidence(title=title, url=url, text=body, score=.5, source_type='web')
    evidence={'id':'publisher-fixture', 'text':body, 'source_url':url, 'source':'발행기관 원문 · 사람 검수 필요: '+title,
              'source_type':'web','score':.5}
    _,data=build_structure(question,{'direct_answer':'yes','facts':[draft],'limitations':[]})
    return {'question':question,'answer':draft, 'answer_mode':'generated','answer_structure':data,
            'question_evidence':[evidence],
            'question_retrieval':[{'status':'ready','query':query,
                                   'foreign_official_candidates':publisher_clause_receipts(question,query,[e])}],
            'provisional_evidence':[evidence]}


def test_archived_wording_restores_exact_qualifier_without_rewriting_body_or_source():
    state=subject()
    original=deepcopy(state)
    text,receipt=repair_issuer_scope(state,DRAFT)
    q=receipt['qualifier']
    assert q['text']==Q[q['start']:q['end']]=='텍스트가 일반 크기일 때'
    assert text==q['inserted_prefix']+DRAFT and receipt['status']=='repaired'
    assert receipt['before_sha256']==text_hash(DRAFT) and receipt['after_sha256']==text_hash(text)
    assert receipt['source_sha256']==text_hash(BODY) and receipt['exception_count']==1
    assert receipt['requires_review'] and not receipt['changes_completion_policy'] and receipt['paid_api_calls']==0
    expected,_,source=admit_issuer_claims({**state,'claims':[text]})
    assert expected[text]['value_concordance']=='aligned' and source['text']==BODY and state==original
    assert repair_issuer_scope({**state,'issuer_scope_repair':receipt},DRAFT)==(DRAFT,None)
    assert repair_issuer_scope(state,text)==(text,None)


@pytest.mark.parametrize('edit,reason', [
    (lambda draft: draft.replace('7대 1','4.5대 1'), 'draft_value_differs_from_operative_limit'),
    (lambda draft: draft.replace('최소','최대'), 'issuer_scope_or_limit_not_admitted'),
    (lambda draft: draft.replace('AAA','AA'), 'draft_edition_or_grade_not_identical'),
    (lambda draft: draft.replace('2.2','2.1'), 'draft_edition_or_grade_not_identical'),
    (lambda draft: draft.replace('텍스트 및','큰 크기 텍스트 및'), 'draft_has_different_applicability'),
    (lambda draft: draft.replace('텍스트 및','모든 텍스트 및'), 'draft_is_not_a_single_unqualified_relation'),
    (lambda draft: draft.replace('텍스트 및','큰 폰트 텍스트 및'), 'draft_is_not_a_single_unqualified_relation'),
    (lambda draft: draft.replace('가집니다','가지지 않습니다'), 'draft_is_not_a_single_unqualified_relation'),
    (lambda draft: draft+' 화면은 파란색입니다.', 'draft_is_not_a_single_unqualified_relation'),
    (lambda draft: draft.replace('시각적 표시는','시각적 표시는, 조건 A일 때'), 'draft_is_not_a_single_unqualified_relation'),
])
def test_counterexamples_remain_intact_and_marked_for_review(edit, reason):
    draft=edit(DRAFT)
    result,receipt=repair_issuer_scope(subject(draft=draft),draft)
    assert result==draft==receipt['before']==receipt['after']
    assert receipt['status']=='review_required' and receipt['reason']==reason


def test_stale_structure_and_unresolved_exception_are_not_repaired():
    state=subject()
    state['answer_structure']['answer_sha256']='tampered'
    assert repair_issuer_scope(state,DRAFT)[1]['reason']=='draft_structure_has_uncertainty'
    modified_q=Q.replace('AAA 등급을','장식에 AAA 등급을')
    assert repair_issuer_scope(subject(question=modified_q),DRAFT)[1]['reason']=='question_or_source_scope_unresolved'


def test_question_proposed_value_is_never_copied_to_the_repaired_answer():
    original_query_with_false_proposal=Q.replace('7대 1','4.5대 1')
    text,receipt=repair_issuer_scope(subject(question=original_query_with_false_proposal),DRAFT)
    assert receipt['status']=='repaired' and text.endswith(DRAFT)
    assert '4.5' not in text and receipt['operative_limit']['source_raw']=='7:1'


def test_only_exact_retained_single_issuer_clause_can_restore_scope():
    state=subject()
    altered={**state['question_evidence'][0], 'text':BODY.replace('7:1','8:1')}
    state['question_evidence']=[altered]
    assert repair_issuer_scope(state,DRAFT)==(DRAFT,None)
    state=subject()
    assert repair_issuer_scope({**state,'document_text':'User uploaded source'},DRAFT)==(DRAFT,None)
    state['correction_evidence']=[{'source_url':'https://other.example/source','text':'Competing source.'}]
    assert repair_issuer_scope(state,DRAFT)==(DRAFT,None)


def test_generalized_for_registered_edition_and_non_ratio_unit_fixture():
    # Synthetic issuer-shaped input to prove scope/units are not WCAG-specific.
    q='RFC 9999의 실내 온도는 최대 35℃인가요?'
    draft='RFC 9999에서 온도는 최대 35℃입니다.'
    body=('#### Section 2.3 Indoor Temperature\n'
          'Indoor temperature shall be at most 35 °C. This limit applies to the measurement chamber.')
    state=subject(draft,q,body,'RFC 9999','https://www.rfc-editor.org/rfc/rfc9999.html','RFC 9999 indoor temperature cap')
    answer,receipt=repair_issuer_scope(state,draft)
    assert answer=='실내에 대해, '+draft and receipt['status']=='repaired'
    assert receipt['operative_limit']['source_raw']=='35 °C' and receipt['operative_limit']['claim_raw']=='35℃'
