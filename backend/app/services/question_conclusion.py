"""Read-only distinction between source-matched facts and question conclusion."""
import math
import re
from app.services.classification_relevance import classification_terms


def question_conclusion(question,answer,verdicts,coverage):
    if not classification_terms(question):return None
    polarity=coverage.get('polarity_audit') or {}
    structured=coverage.get('structured_answer') or {}
    limits=structured.get('limitations',[]) if structured.get('status')=='validated' else []
    pending=bool(polarity.get('requires_review') or limits)
    findings=coverage.get('answer_quality',{}).get('findings',[])
    excluded={r.get('claim') for r in findings if isinstance(r,dict)}
    supported=[]
    for row in verdicts:
        text=row.get('claim');confidence=row.get('confidence')
        if (row.get('human_reviewed') or row.get('human_decision') is not None
                or row.get('verification_method')!='nli' or row.get('label')!='supported'
                or type(confidence) not in {int,float} or not math.isfinite(confidence) or not .8<=confidence<=1
                or not isinstance(text,str) or text not in answer or text in excluded
                or re.match(r'^\s*(?:예|네|아니요|아니오)(?:[\s.!。,]|$)',text)):continue
        supported.append(text)
    spans=[r['question_span'] for r in limits if isinstance(r,dict)
        and isinstance(r.get('question_span'),str) and r['question_span'] in question]
    if pending and not spans:spans=[question]
    return {'method':'question-conclusion-v56','question':question,
        'status':'partial_supported' if pending and supported else
            'no_supported_facts' if not supported else
            'question_relation_confirmed' if polarity.get('status')=='confirmed_relation' else 'unassessed',
        'supported_claims':list(dict.fromkeys(supported)),'unconfirmed_question_spans':spans,
        'requires_review':pending,'source_consistency_only':True,'changes_completion_policy':False,
        'note':'문장–근거 일치와 질문의 최종 결론을 분리한 표시입니다. 부분 사실 지지가 예·아니요의 입증이나 현실의 절대적 참을 뜻하지 않습니다.'}
